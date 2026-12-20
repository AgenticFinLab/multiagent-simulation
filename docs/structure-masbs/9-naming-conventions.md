# 9 · Naming Conventions

This page is the naming contract for the framework. New code and docs should
follow it; old aliases are not maintained.

## 9.1 Rule: name the thing, not the layer

A name must answer:

```text
what is this value?
which layer does it belong to?
is it an index, an envelope, a model message, transport or a policy?
```

Avoid bare names such as `raw`, `item`, `obj`, `ctx` when the value has a
more precise role. `Payload`, `MafMessage`, `DataRef` and `DataStore` are type
names with fixed meanings; do not use them as generic variable names. Short
local names are allowed only inside a very small scope where the meaning is
obvious.

## 9.2 Data names

```text
Payload       content + metadata + DataRef indices; one output/edge value
PayloadBatch  one input port's ordered Payloads for one Node.run call
DataRef       one external data index (id/uri/kind/media_type/stats/qualified id)
Payload.metadata  inline JSON annotations; ref_roles may name DataRefs
Payload.data_refs ordered tuple[DataRef]; use refs_by_id/refs_by_kind views
Envelope      envelope_id + Payload + source/target/edge fields
MafMessage    MAF model-layer message (text-only contents + Payload in `additional_properties["masbs_payload"]`)
```

PayloadBatch is input-side only. Node.run returns one Payload per output port.
Do not introduce `TransferPayload` or `RuntimePayload`; the index/loaded
distinction is expressed by DataRef URI and lazy loading.

Data loading:

```text
DataLoader   lazy read/stat protocol for DataRefs
DataStore    write/load/stat ABC for written data files
LocalDataStore  default local bytes store
NodeDataWriter     node/round-scoped write facade for clients
written_file_index  per-round list of written files (path/size/hash)
data_write_stats   per-node write count/bytes/seconds

DataRef kinds (examples):
  image / audio / latent / json / entropy / ...
  entropy ref id: call-0000:entropy
```

## 9.3 Envelope and round names

```text
Envelope          current-round transport envelope
RoundEnvelope     cross-round envelope (envelope_id + Payload + source/target)
RoundTransition   controller output at a round boundary
RoundTransitionContext
RoundEnvelopeRoute
```

The JSON names must match the in-memory names:

```text
envelopes
envelope_id
payload
```

Legacy `messages` / `message_id` names are not produced or accepted.

## 9.4 Node names

```text
MafAgentNode
RuntimeSampleSourceNode
RuntimeSourceNode
PayloadSourceNode
PayloadSinkNode
PayloadTransformNode
```

The source node class says which payload it emits; the sink/transform classes
say which payload they consume/produce.

## 9.5 Port-policy method names

Input policy:

```text
merge_current_round_envelopes(...)  current-round Envelope[] -> PayloadBatch
merge_cross_round_envelopes(...)    current Envelope[] + RoundEnvelope[]
                                    -> PayloadBatch
prepare_node_input(...)  PayloadBatch -> PayloadBatch
```

Output policy:

```text
process_payload(...)              Payload -> Payload
```

Data generation is not an output-policy hook: a node writes bytes through
`DataStore.write_data(...)` and returns a `Payload` with the resulting
DataRef.

Every method name states both the operation and the payload form it handles.

## 9.6 Context names

```text
NodeRunContext        protocol passed to Node.run and policies
MafNodeRunContext     MAF-backed implementation
node_context          public parameter name in node/policy code
workflow_context      MAF WorkflowContext, internal to executors only
transition_context    RoundTransitionController input
```

Inside executors, these three contexts must never share the same variable name.

## 9.7 Collection and loop names

Prefer the role over a generic word:

```text
port_payload_batch
outputs_by_port
raw_node_config / raw_edge_config / raw_round_config
node_config_mapping / edge_config_mapping
cross_round_envelopes
edge_envelopes
```

Avoid `inputs`, `outputs`, `raw`, `item`, `payload` when the scope is more than
a few lines.

Node input mappings use:

```text
port_payload_batch: Mapping[str, PayloadBatch]
```

Each key is one input port; each value is that port's single batch.

## 9.8 Recording and timing names

```text
outgoing_edges[].envelope
final_outputs[].envelope
round_envelopes -> cross_round_envelopes (backend/executor parameters)
data_write_stats
payload_transform_functions
environment.data_store
RoundTransitionContext.derive_seed
RunConfigParser / SampleSource / RoundBoundary / SampleSummaryWriter
input_merge_envelopes_duration_seconds
input_prepare_node_input_duration_seconds
```

A JSON key must not use a different domain word than the in-memory field.

## 9.9 Comments and imports

- comments are complete lines; they do not share a line with code;
- the only inline comments allowed are tool directives such as `# noqa` and
  `# pragma: no cover`;
- imports are grouped as Standard library / Third-party / First-party;
- a module starts with a docstring and, for core modules, a `# Layer:` header.

## 9.10 Removed names

These are not accepted anywhere in current code or current run folders:

```text
old transport/runtime split  -> Payload + DataRef index model
old decode_transfer_payload  -> prepare_node_input
old process_transfer_payload -> process_payload
old encode_runtime_payload   -> node uses DataStore.write_data
TopologyRunContext           -> NodeRunContext
MafNodeContext               -> MafNodeRunContext
process_port                 -> merge_current_round_envelopes / merge_cross_round_envelopes
ctx                          -> node_context / transition_context / workflow_context
initial_round_envelope_routes -> round_envelope_routes
round_message_delivery.json  -> round_envelope_delivery.json
outgoing_edges[].message     -> outgoing_edges[].envelope
final_outputs[].message      -> final_outputs[].envelope
```

## 9.11 `additional_properties` keys

`MafMessage.additional_properties`:

```text
MafMessage.contents                            text-only Content
additional_properties["masbs_payload"]          Payload (or port_id -> Payload)
additional_properties["masbs_input_port_id"]    node-local input port id
additional_properties["masbs_data_loader"]      data store/loader for lazy refs
additional_properties["masbs_data_writer"]      NodeDataWriter (client -> store)
```

`AgentResponse.additional_properties`:

```text
additional_properties["masbs_output_payload"]    explicit output Payload (content/metadata/external refs)
```

`additional_properties["masbs_payload"]` carries the index-only Payload, not loaded media.
There is no `masbs_runtime_payload`, `multimodal_refs` or bare
`additional_properties["payload"]` alias.

## 9.12 Message-construction hook

```text
Node.build_client_messages(...) -> list[MafMessage]
      definition: Node base contract
      implementation: MafAgentNode (native-MAF adapter)
```

`Node` provides the hook definition so every node family has a uniform
extension point; `MafAgentNode` inherits it and implements the chat-specific
behavior. The name says what the method produces: the complete message list
handed to the MAF ChatClient. It prepares both parts:

```text
system message   from self.system_prompt (resolved by MafAgentNode from masbs_config)
user messages    from input PayloadBatches / agent config user_message
```

`MafAgentNode.invoke_agent(...)` is the separate per-call hook for
session/options/tools; it does not build prompt text.

## 9.14 Multimodal identity

```text
<group_id>--<item_id>          qualified DataRef id
<group_id--item_id>            client-text placeholder
```

`DataRef.id` is the identity; `uri` is the location. Callers use
`qualify_multimodal_id` / `ensure_multimodal_id` when creating a ref, so the
same local item id can appear under different groups. A Payload rejects
duplicate DataRef ids. `masbs/utils/multimodal_ids.py` is the single source for
qualification, splitting and placeholder parsing.

## 9.15 Config identifiers

Topology config identifiers must name both the role and the config object type:

```text
node id            <role>_node
input port id      input_<role>_port
output port id     output_<role>_port
edge id            edge_<source_node>_to_<target_node>
round route id     route_<name>
```

Example:

```yaml
nodes:
  - id: question_node
    output_ports:
      - id: output_question_port

  - id: solver_node
    input_ports:
      - id: input_question_port
    output_ports:
      - id: output_answer_port

edges:
  - source_port: question_node.output_question_port
    target_port: solver_node.input_question_port
    edge_id: edge_question_node_to_solver_node

output_ports:
  - node_id: solver_node
    port_id: output_answer_port
```

Rules:

- `node_id` must end in `_node`;
- input port ids start with `input_` and end with `_port`;
- output port ids start with `output_` and end with `_port`;
- edge ids start with `edge_` and contain `_to_`;
- route ids start with `route_`;
- references use `node_id.port_id`, e.g.
  `question_node.output_question_port`.

The type word is part of the identifier, not only the surrounding YAML key.
