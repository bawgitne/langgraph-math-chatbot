"""LangGraph state graph assembly for the AI Chatbot MVP pipeline.

Defines the graph: IntentClassifier → (Executor | ClarificationAgent) → END
with a re-classification loop from ClarificationAgent back to IntentClassifier.
"""

from langgraph.graph import END, StateGraph

from app.models.state import ChatState
from app.nodes.clarification_agent import clarification_agent_node
from app.nodes.executor import executor_node
from app.nodes.intent_classifier import intent_classifier_node
from app.nodes.routing import route_decision

# Build the state graph
workflow = StateGraph(ChatState)

# Add nodes
workflow.add_node("intent_classifier", intent_classifier_node)
workflow.add_node("clarification_agent", clarification_agent_node)
workflow.add_node("executor", executor_node)

# Set entry point
workflow.set_entry_point("intent_classifier")

# Add conditional edge from intent_classifier using route_decision
workflow.add_conditional_edges(
    "intent_classifier",
    route_decision,
    {
        "execute": "executor",
        "clarify": "clarification_agent",
    },
)

# Add edge: clarification_agent → intent_classifier (re-classification loop)
workflow.add_edge("clarification_agent", "intent_classifier")

# Add edge: executor → END
workflow.add_edge("executor", END)

# Compile the graph
graph = workflow.compile()


async def invoke_graph(message: str) -> dict:
    """Invoke the compiled LangGraph pipeline with a user message.

    Creates an initial ChatState and runs the graph to completion.

    Args:
        message: The user's input message.

    Returns:
        The final state dict after graph execution.
    """
    initial_state: ChatState = {
        "message": message,
        "combined_message": "",
        "current_intent": None,
        "intent_confidence": 0.0,
        "top_intents": [],
        "clarification_count": 0,
        "clarification_history": [],
        "response": None,
        "diagram_code": None,
        "manim_code": None,
        "error": None,
        "route_decision": "",
        "provider_used": None,
        "duration_ms": 0,
    }

    result = await graph.ainvoke(initial_state)
    return result
