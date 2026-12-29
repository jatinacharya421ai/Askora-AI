"""router -> guard -> exactly one specialist -> end."""

from langgraph.graph import END, START, StateGraph

from ..agents import chat, coding, files, rag, search, vision
from .context import TurnContext, TurnState
from .router import guard, route

SPECIALISTS = {
    "chat": chat.answer,
    "search": search.answer,
    "coding": coding.answer,
    "pdf": files.make_pdf,
    "ppt": files.make_slides,
    "image": files.make_image,
    "vision": vision.answer,
    "rag": rag.answer,
}


def build_graph():
    graph = StateGraph(TurnState, context_schema=TurnContext)
    graph.add_node("router", route)
    graph.add_node("guard", guard)
    graph.add_edge(START, "router")
    graph.add_edge("router", "guard")
    for name, node in SPECIALISTS.items():
        graph.add_node(name, node)
        graph.add_edge(name, END)
    graph.add_conditional_edges("guard", lambda state: state["agent"], list(SPECIALISTS))
    return graph.compile()
