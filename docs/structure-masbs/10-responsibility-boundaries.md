# 10 · Responsibility Boundaries and Audit

This page is the audit record for layer ownership. A layer may use only the
inputs and produce only the outputs listed here; code that needs another
layer's job must call that layer explicitly, not take the job over.

## 10.1 Canonical ownership

| Layer | Owns | Must not own |
|---|---|---|
| YAML config | graph, ports, edges, round count/routes, explicit class paths, agent prompt refs | Python algorithms, prompt text, hidden defaults |
| Agent config | `sys_message`, `user_message`, client/generation config | topology routing, payload merge, edge decisions |
| Agent factory | native `agent_framework.Agent` construction | prompt/message application, topology execution |
| `Node.build_client_messages` | base message-boundary contract; must raise when not implemented | prompt wording authoring, edge routing |
| `MafAgentNode.build_client_messages` | native-MAF adapter implementing the base contract: `PayloadBatch` → `MafMessage[]`; applies agent prompt config | prompt wording authoring, edge routing |
| `Node.run` | business logic, one Payload per output port | Envelope construction, edge routing, round control |
| Input port policy | `Envelope[]`/`RoundEnvelope[]` → `PayloadBatch`; `prepare_node_input` validation | prompt text, model calls, edge routing |
| Output port policy | `Payload` → `Payload` | prompt, routing, model calls |
| `EdgeEnvelopeTransform` | one `Envelope` → one `Envelope`, transport adaptation | prompt/template, fan-in, splitting, active-edge decisions |
| `TopologyController` | active edges / stop decision | prompt, payload merge, direct delivery |
| `RoundTransitionController` | round boundary and `RoundEnvelope[]` description | direct delivery, prompt rendering |
| Recorder / DataStore | records and written-data files | business scoring, prompt text |
| Evaluation / interface | analysis and read-only presentation | execution or topology mutation |

## 10.2 Audit result

| Finding | Severity | Status |
|---|---|---|
| Edge transforms carried prompt templates (`PromptTextEdgeEnvelopeTransform` and MMMU `transform_config.template_ref`) | high | removed; all shipped `envelope_transforms` are empty |
| Input policy `LLMAggregateNodePortPolicy` carried a prompt template and called a text generator | high | removed from core; no shipped config used it |
| `DebateRoundInputPolicy` rendered round-specific prompts inside an input port policy | high | fixed: policy is pure merge; `DebateNode.build_client_messages` renders prompt |
| `SingleSolverNode.build_client_messages` appends hint text before message building | medium | accepted as a native-MAF node adapter (plan A); hint text lives in `masbs.prompts.gsm8k` |
| `DebateNode` reads `init_prompt_ref` / `round_prompt_ref` from `node_config` | low | accepted example adapter; prompt text lives in `masbs.prompts`; no policy/edge prompt |
| `MafAgentNode.build_client_messages` applies agent prompt config instead of the agent object | medium | accepted plan A compromise: native MAF Agent is not wrapped; documented in code |
| `MafAgentFactory` returns native `Agent`; prompt refs are resolved by `MafAgentNode` | medium | accepted plan A boundary; public factory contract unchanged |
| Dynamic example controller used evaluation answer extraction to choose active edges | medium | fixed: controller only applies question-length budget; VoteNode owns answer validity |
| Single example round controller used evaluation answer extraction to build the next round payload | medium | fixed: output port policy extracts `extracted_answer` metadata; controller only routes it |
| `SingleAnswerOutputPolicy` performs answer extraction | low | accepted per output-policy contract: Payload validation/filtering; controller stays pure routing |
| `Callable*` policies/transforms can execute arbitrary user code | low | extension point by design; contract documented, not enforceable |
| `Payload.metadata` vs `Envelope.metadata` | low | roles defined: payload business annotations vs transport metadata |

## 10.3 Accepted plan-A boundary

MASBS deliberately keeps:

```text
MafAgentFactory.from_config(config) -> agent_framework.Agent
```

It does **not** wrap or subclass the native MAF Agent. The native Agent accepts
only `MafMessage[]`, while MASBS inputs are `PayloadBatch`. Therefore:

```text
PayloadBatch
  -> MafAgentNode.build_client_messages
  -> MafMessage[]
```

`MafAgentNode` is the single adapter. Prompt content remains in agent config.
This is a deliberate compromise, not an accidental prompt owner. See the
wrapper discussion comments next to `MafAgentNode.invoke_agent` and
`MafAgentFactory.from_config`.

## 10.4 Resolved migrations

### Debate input policy

`DebateRoundInputPolicy` now only merges the question with peer answers as
Payload metadata. `examples.debate.nodes:DebateNode` selects the round prompt
and builds the native MAF message list. Prompt refs live in `node_config` as
explicit adapter config; the question Payload's data refs are preserved.

### Core model-calling input policy

`LLMAggregateNodePortPolicy` / `TextGenerator` were removed from core because
they combined input merging, prompt templates and a model call in one layer.
No shipped config used them.

### Dynamic / Single controllers

`AdaptiveWorkerSelectionController` no longer imports evaluation: it only applies
the question-length budget and the vote node owns answer validity.
`SingleAnswerBindingController` no longer parses responses: the single solver's
output port policy stores `extracted_answer` metadata and the controller routes
it into the next-round `RoundEnvelope`.

## 10.5 Non-negotiable invariants

```text
edge transform      != prompt/template layer
input port policy   != model/prompt layer
output port policy  != routing layer
node                != Envelope/routing owner
controller          != direct sender or model caller
evaluation          != execution path
interface           != writer
```
