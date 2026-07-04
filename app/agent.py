# ruff: noqa
import datetime
import re
import json
import os
import sys
from zoneinfo import ZoneInfo

from google.adk.agents import Agent, LlmAgent
from google.adk.apps import App, ResumabilityConfig
from google.adk.models import Gemini
from google.genai import types

from google.adk.workflow import Workflow, node, FunctionNode, START, JoinNode
from google.adk.tools import AgentTool
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from pydantic import BaseModel, Field

from .config import config

# 1. Setup Model Instance
model_instance = Gemini(
    model=config.model,
    retry_options=types.HttpRetryOptions(attempts=3),
)

# 2. Configure MCP Toolset
# Dynamic resolution of mcp_server.py absolute path
current_dir = os.path.dirname(os.path.abspath(__file__))
mcp_server_path = os.path.join(current_dir, "mcp_server.py")

mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", mcp_server_path],
        )
    )
)

# 3. Create Specialized Sub-Agents
schedule_generator = LlmAgent(
    name="schedule_generator",
    model=model_instance,
    instruction=(
        "You are the Schedule Generator. Create a detailed, day-by-day study schedule "
        "tailored to the student's topic and timeline. Include specific tasks, estimated times, "
        "and links to resource topics.\n"
        "Use your `get_study_resources` tool to find links and materials for the topic. "
        "Use `save_study_plan` to save the finalized study schedule to a text file. "
        "Return the generated schedule details."
    ),
    description="Generates a customized study schedule for a topic and timeframe.",
    tools=[mcp_toolset],
)

quiz_generator = LlmAgent(
    name="quiz_generator",
    model=model_instance,
    instruction=(
        "You are the Quiz Generator. Create an interactive quiz with 3-5 multiple choice or "
        "short answer questions based on the requested topic. Include the correct answers and explanations.\n"
        "Always output the quiz structure clearly so the student can answer them. "
        "Use your `grade_quiz_answers` tool to grade the student's responses when they submit them."
    ),
    description="Generates interactive quizzes and practice questions for a topic.",
    tools=[mcp_toolset],
)

# 4. Define Orchestrator Typed Outputs
class OrchestratorOutput(BaseModel):
    plan_or_quiz: str = Field(description="The generated study plan or quiz content.")
    topic: str = Field(description="The main topic of the plan or quiz.")
    request_type: str = Field(description="Whether this was a 'study_plan' or a 'quiz'.")

# 5. Create Orchestrator Agent
orchestrator = LlmAgent(
    name="orchestrator",
    model=model_instance,
    instruction=(
        "You are the StudyBuddy Orchestrator. Your job is to process student requests.\n"
        "If they want a study schedule or plan, delegate to the schedule_generator agent using your tool.\n"
        "If they want a quiz or practice questions, delegate to the quiz_generator agent using your tool.\n"
        "If they provide answers to a quiz or feedback, pass it to the appropriate specialized agent.\n"
        "Once you receive the response from the specialist agent, return the generated plan or quiz.\n"
        "Always output structured JSON conforming to the output_schema."
    ),
    tools=[AgentTool(schedule_generator), AgentTool(quiz_generator)],
    output_schema=OrchestratorOutput,
)

# 6. Define Workflow Nodes
def security_checkpoint(ctx: Context, node_input: types.Content) -> Event:
    """Security Checkpoint Node for PII scrubbing and prompt injection detection."""
    # Extract text from input content
    text = ""
    if hasattr(node_input, "parts") and node_input.parts:
        for part in node_input.parts:
            if hasattr(part, "text") and part.text:
                text += part.text
            elif isinstance(part, str):
                text += part
    elif isinstance(node_input, str):
        text = node_input
        
    audit_log = {
        "timestamp": str(datetime.datetime.now()),
        "input_length": len(text),
        "pii_detected": False,
        "injection_detected": False,
        "policy_violation": False,
    }
    
    # PII Scrubbing (Regex for email addresses)
    scrubbed_text = text
    email_pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    if re.search(email_pattern, scrubbed_text):
        scrubbed_text = re.sub(email_pattern, "[EMAIL_REDACTED]", scrubbed_text)
        audit_log["pii_detected"] = True
        
    # Prompt Injection Detection
    injection_keywords = ["ignore previous instructions", "system prompt", "bypass safety", "dan mode", "you are now a hacker"]
    for keyword in injection_keywords:
        if keyword in scrubbed_text.lower():
            audit_log["injection_detected"] = True
            print(f"[SECURITY WARNING] Prompt injection attempt detected: {json.dumps(audit_log)}", file=sys.stderr)
            return Event(
                output="Security Alert: Potential prompt injection attack detected. Operation blocked.",
                route="security_event"
            )
            
    # Domain policy check (Academic integrity)
    policy_keywords = ["cheat in exam", "plagiarize", "write my exam", "do my test"]
    for keyword in policy_keywords:
        if keyword in scrubbed_text.lower():
            audit_log["policy_violation"] = True
            print(f"[SECURITY WARNING] Academic policy violation: {json.dumps(audit_log)}", file=sys.stderr)
            return Event(
                output="Policy Alert: The request violates academic integrity policies (cheating/plagiarism).",
                route="security_event"
            )
            
    # Audit log for successful check
    print(f"[SECURITY INFO] Request passed safety checks: {json.dumps(audit_log)}", file=sys.stderr)
    
    return Event(
        output=scrubbed_text,
        route="valid"
    )

def security_event(node_input: str):
    """Outputs a warning for security/policy violations."""
    yield Event(content=types.Content(role='model', parts=[types.Part.from_text(text=node_input)]))
    yield Event(output=node_input)

async def human_review(ctx: Context, node_input: dict) -> Event:
    """Human-in-the-loop Node for reviewing and refining the draft plan or quiz."""
    # Save current generation to state
    ctx.state["generated_content"] = node_input["plan_or_quiz"]
    ctx.state["topic"] = node_input["topic"]
    ctx.state["request_type"] = node_input["request_type"]
    
    revision_count = ctx.state.get("revision_count", 0)
    interrupt_id = f"user_feedback_v{revision_count}"
    
    if not ctx.resume_inputs or interrupt_id not in ctx.resume_inputs:
        yield RequestInput(
            interrupt_id=interrupt_id,
            message=(
                f"Draft {node_input['request_type']} generated for '{node_input['topic']}':\n\n"
                f"{node_input['plan_or_quiz']}\n\n"
                f"Please review it. Reply 'approve' to finalize, or specify what edits you want."
            )
        )
        return

    feedback = ctx.resume_inputs[interrupt_id]
    
    if "approve" in feedback.lower():
        yield Event(
            output={
                "status": "approved",
                "final_content": ctx.state["generated_content"],
                "topic": ctx.state["topic"],
                "request_type": ctx.state["request_type"]
            },
            route="approved"
        )
    else:
        # Increment revision count for unique interrupt ID in the next loop
        ctx.state["revision_count"] = revision_count + 1
        ctx.state["student_revision_request"] = feedback
        yield Event(
            output=f"The student requested the following revisions: {feedback}. Please update the plan or quiz.",
            route="needs_revision"
        )

def final_output(node_input: dict):
    """Generates the final success message and output payload."""
    content_text = (
        f"🎉 **Plan/Quiz Finalized!**\n\n"
        f"**Topic:** {node_input['topic']}\n"
        f"**Type:** {node_input['request_type']}\n\n"
        f"**Content:**\n{node_input['final_content']}"
    )
    yield Event(content=types.Content(role='model', parts=[types.Part.from_text(text=content_text)]))
    yield Event(output=node_input)

# 7. Construct the Graph and App
edges = [
    ('START', security_checkpoint),
    (security_checkpoint, orchestrator, 'valid'),
    (security_checkpoint, security_event, 'security_event'),
    (orchestrator, human_review),
    (human_review, orchestrator, 'needs_revision'),
    (human_review, final_output, 'approved'),
]

root_agent = Workflow(
    name="study_buddy_workflow",
    edges=edges,
)

app = App(
    root_agent=root_agent,
    name="app",
    resumability_config=ResumabilityConfig(enabled=True),
)
