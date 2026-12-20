# MASim configuration template

`configs/_template/` is the current, schema-valid MASim configuration
reference for the generic framework core. It consists of:

| file | purpose |
|---|---|
| `main.yml` | root blocks (`setting`, `communication`, `ray`) and `!include` links |
| `topology.yml` | sources / connections, optional round and controller declarations |
| `players.yml` | Player classes and per-player config |
| `example_player.py` | minimal runnable Player used by the template |

`topology.yml` exercises the full current topology core configuration:
`nodes` port declarations, `controller`, `round`, `output_ports`, and static
`round_envelope_routes`. The route declaration is compiled into the Topology;
the Simulator only injects envelopes returned by a configured
`RoundTransitionController` (the template does not ship one).

`main.yml` can be loaded with `masim.utils.config.load_config()` and checked by
`masim.simulator.config_schema.load_and_validate_config()`. There is no
console-script entry point; from the repository root the bundled example runs
through the module-level function:

```python
from masim.simulator.general_simulator import run

run(scenario="template", default_config="configs/_template/main.yml")
```

This is not the archived MASBS seven-block schema. In the current MASim core:

- a node is created from a `players` entry; there is no `node_class` or
  `node_config`;
- the graph lives in `topology.sources` / `topology.connections` (optionally
  `topology.nodes` for port overrides);
- there are no `data`, `agents`, `training`, `log`, or `evaluation` blocks;
- `topology.stop_mode` does not exist; edge control uses
  `topology.controller` and `topology.round.transition_controller`.

The original MASBS templates are preserved under
[`docs/structure-masbs/configs/_template/`](../docs/structure-masbs/configs/_template/)
as historical discussion record. The field-by-field migration comparison is in
[`docs/structure/15-masbs-template-migration.md`](../docs/structure/15-masbs-template-migration.md).
