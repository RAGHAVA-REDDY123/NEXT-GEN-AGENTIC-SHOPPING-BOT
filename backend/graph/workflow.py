from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from backend.agents.shopping_agent import shopping_agent_node
from backend.graph.state import AgentState
from backend.services.comparison_service import comparison_pipeline, is_comparison_query
from backend.tools.shopping_tools import ALL_SHOPPING_TOOLS


def _get_latest_query(messages):
    latest_human = None
    for message in messages:
        if getattr(message, "type", "") in ("human", "user"):
            latest_human = message
    target_message = latest_human if latest_human is not None else messages[-1]
    return str(getattr(target_message, "content", ""))


def route_entry(state):
    messages = state.get("messages", [])
    if not messages:
        return "shopping_agent"
    query = _get_latest_query(messages)
    if is_comparison_query(query):
        return "comparison_pipeline"
    return "shopping_agent"


def comparison_pipeline_node(state):
    messages = state.get("messages", [])
    query = _get_latest_query(messages) if messages else ""
    history = messages[:-1] if len(messages) > 1 else []
    result = comparison_pipeline.run(query, history=history)
    return {"messages": [AIMessage(content=result.get("content", ""))]}


def build_shopping_graph(checkpointer=None):
    workflow = StateGraph(AgentState)

    workflow.add_node("shopping_agent", shopping_agent_node)
    workflow.add_node("tools", ToolNode(ALL_SHOPPING_TOOLS))
    workflow.add_node("comparison_pipeline", comparison_pipeline_node)

    workflow.add_conditional_edges(
        START,
        route_entry,
        {"comparison_pipeline": "comparison_pipeline", "shopping_agent": "shopping_agent"},
    )
    workflow.add_conditional_edges(
        "shopping_agent",
        tools_condition,
        {"tools": "tools", END: END},
    )
    workflow.add_edge("tools", "shopping_agent")
    workflow.add_edge("comparison_pipeline", END)

    memory = checkpointer if checkpointer is not None else MemorySaver()
    return workflow.compile(checkpointer=memory)


shopping_workflow = build_shopping_graph()
