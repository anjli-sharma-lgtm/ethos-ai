"""Decide what a request is allowed to do. Plain rules, no model involved."""
import re

# Every action the app will ever run. "ask" works now; the others get a workspace in Phase 5.
ACTIONS = ("ask", "explain", "compare", "assess", "checklist", "summarize")

OUT_OF_SCOPE = re.compile(
    r"^\W*(?:please |can you |could you |now )*"
    r"(delete|remove|rename|open|run|execute|install|download|send|email|browse|google|search the (?:web|internet))\b", re.I)
FOLLOW_UP = re.compile(
    r"^(?:and|but|why|what about|how about|tell me more|explain more|give (?:me )?an example)\b"
    r"|\b(?:it|its|they|them|their|these|those|this(?! (?:document|paper|report)))\b", re.I)

REFUSAL = ("I can only answer questions about the NITI Aayog Responsible AI document. "
           "I cannot run commands, browse the web, send messages or work with your files.")


def route(question):
    """Return (action, reason). The action is None when the request is refused."""
    match = OUT_OF_SCOPE.search(question)
    if match:
        return None, f"'{match.group(1).lower()}' is not an allowed action"
    return "ask", "Question typed in the Ask workspace"


def expand_follow_up(question, previous):
    """'How is it different?' cannot be searched alone, so put the previous question in front."""
    if previous and len(question.split()) <= 12 and FOLLOW_UP.search(question):
        return f"{previous} {question}"
    return question
