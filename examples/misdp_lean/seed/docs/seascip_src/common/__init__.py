"""Cross-stage infrastructure shared by the stages: the run configuration (``config``), paths and the run layout (``paths``,
``artifacts``), data models and shared types (``core_models``, ``types``), CPU slots, run state and versions (``slots``, ``state``,
``versions``), opaque instance ids and their key (``opaque``, ``keystore``), owned child processes (``owned``), the evaluation
environment guard (``envguard``), the training panel (``training``) and the MISDP task description (``taskspec``).  The model
adapters, models configuration and prompts are in ``llm/``."""
