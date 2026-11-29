"""LangGraph workflow. `graph` is compiled without a checkpointer (Safe-Agents loads it);
the CLI compiles its own copy of `builder` with MemorySaver for interrupts."""
from langgraph.graph import END, START, StateGraph

from agent import nodes
from agent.nodes import State

builder = StateGraph(State)

builder.add_node("intake", nodes.intake)
builder.add_node("scope_intent", nodes.scope_intent)
builder.add_node("clarify", nodes.clarify)
builder.add_node("scan", nodes.scan)
builder.add_node("classify", nodes.classify)
builder.add_node("plan", nodes.plan)
builder.add_node("safety_gate", nodes.safety_gate)
builder.add_node("evaluator", nodes.evaluator)   # routes itself via Command
builder.add_node("approval", nodes.approval)
builder.add_node("execute", nodes.execute)
builder.add_node("report", nodes.report)

builder.add_edge(START, "intake")
builder.add_conditional_edges("intake", nodes.route_after_intake,
                              {"scope_intent": "scope_intent", "end": END})
builder.add_conditional_edges("scope_intent", nodes.route_after_scope,
                              {"scan": "scan", "clarify": "clarify", "end": END})
builder.add_conditional_edges("clarify", nodes.route_on_error("scope_intent"),
                              {"scope_intent": "scope_intent", "end": END})
builder.add_conditional_edges("scan", nodes.route_on_error("classify"),
                              {"classify": "classify", "end": END})
builder.add_edge("classify", "plan")
builder.add_edge("plan", "safety_gate")
builder.add_conditional_edges("safety_gate", nodes.route_on_error("evaluator"),
                              {"evaluator": "evaluator", "end": END})
builder.add_conditional_edges("approval", nodes.route_after_approval,
                              {"execute": "execute", "end": END})
builder.add_edge("execute", "report")
builder.add_edge("report", END)

graph = builder.compile()
