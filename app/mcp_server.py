import sys
import os
from mcp.server.fastmcp import FastMCP

# Create a FastMCP server
mcp = FastMCP("StudyBuddy MCP Server")

@mcp.tool()
def get_study_resources(topic: str) -> str:
    """Retrieves high-quality learning resources and reference links for a study topic.

    Args:
        topic: The subject or topic to find study materials for.
    """
    resources = {
        "python": (
            "Python Basics Study Plan:\n"
            "- Python Official Documentation: https://docs.python.org/3/\n"
            "- Real Python Tutorials: https://realpython.com/\n"
            "- W3Schools Python Guide: https://www.w3schools.com/python/\n"
            "- Interactive Exercises: https://www.hackerrank.com/domains/python"
        ),
        "html": (
            "HTML Fundamentals:\n"
            "- MDN Web Docs HTML guide: https://developer.mozilla.org/en-US/docs/Web/HTML\n"
            "- W3Schools HTML Tutorial: https://www.w3schools.com/html/\n"
            "- HTML5 Cheat Sheet: https://htmlcheatsheet.com/"
        ),
        "css": (
            "CSS Styling Guides:\n"
            "- MDN Web Docs CSS guide: https://developer.mozilla.org/en-US/docs/Web/CSS\n"
            "- CSS-Tricks: https://css-tricks.com/\n"
            "- Flexbox Froggy (interactive layout game): https://flexboxfroggy.com/"
        ),
        "javascript": (
            "JavaScript Programming:\n"
            "- MDN Web Docs JS guide: https://developer.mozilla.org/en-US/docs/Web/JavaScript\n"
            "- JavaScript.info: https://javascript.info/\n"
            "- Eloquent JavaScript: https://eloquentjavascript.net/"
        )
    }
    
    # Simple match based on keyword
    topic_lower = topic.lower()
    for key, value in resources.items():
        if key in topic_lower:
            return value
            
    return (
        f"General Resources for '{topic}':\n"
        f"- Google Search: https://www.google.com/search?q={topic}+tutorials\n"
        f"- Wikipedia: https://en.wikipedia.org/wiki/{topic}\n"
        f"- Khan Academy: https://www.khanacademy.org/search?page_search_query={topic}"
    )

@mcp.tool()
def save_study_plan(topic: str, schedule_details: str) -> str:
    """Saves a generated study plan to a local text file.

    Args:
        topic: The topic of the study plan.
        schedule_details: The day-by-day plan content.
    """
    try:
        # Create a clean file name
        safe_topic = "".join(c for c in topic if c.isalnum() or c in (" ", "_", "-")).rstrip()
        safe_topic = safe_topic.replace(" ", "_").lower()
        filename = f"study_plan_{safe_topic}.txt"
        
        with open(filename, "w", encoding="utf-8") as f:
            f.write(f"=== STUDY PLAN: {topic.upper()} ===\n\n")
            f.write(schedule_details)
            
        return f"Successfully saved study plan to local file: '{filename}'"
    except Exception as e:
        return f"Failed to save study plan: {str(e)}"

@mcp.tool()
def grade_quiz_answers(questions: list[str], user_answers: list[str], correct_answers: list[str]) -> str:
    """Grades a user's quiz answers against the correct answers and provides a feedback report.

    Args:
        questions: The list of quiz questions.
        user_answers: The student's answers.
        correct_answers: The correct answers.
    """
    if not questions or not user_answers or not correct_answers:
        return "Error: Incomplete data to grade the quiz."
        
    num_questions = min(len(questions), len(user_answers), len(correct_answers))
    score = 0
    report = []
    
    for i in range(num_questions):
        q = questions[i]
        ua = user_answers[i].strip()
        ca = correct_answers[i].strip()
        
        is_correct = ua.lower() == ca.lower()
        if is_correct:
            score += 1
            status = "✅ Correct"
        else:
            status = f"❌ Incorrect (Your answer: '{ua}' | Correct answer: '{ca}')"
            
        report.append(f"Q{i+1}: {q}\n   Result: {status}")
        
    grade = (score / num_questions) * 100
    report_str = "\n\n".join(report)
    return (
        f"=== QUIZ GRADE REPORT ===\n"
        f"Score: {score}/{num_questions} ({grade:.1f}%)\n\n"
        f"{report_str}\n\n"
        f"Keep practicing to improve your skills!"
    )

if __name__ == "__main__":
    mcp.run()
