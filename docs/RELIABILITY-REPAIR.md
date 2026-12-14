# Reliability repair after operator feedback

Production readiness is unproven. Earlier suite/install passes did not establish product fitness.

Observed defect: one failed browser polling request stopped observation and unlocked controls while the backend could still be running; reloading discarded the active job view.

Repair: keep scan ownership and collected evidence on a failed observation; retry at 1/2/4 seconds; expose manual reconnect after repeated failure; distinguish an authoritative missing job from temporary disconnection; discover an active backend job on page load. History-refresh errors do not turn a completed scan into a connection failure.

Verification: four JavaScript recovery scenarios pass (transient failure, retry exhaustion/manual reconnect, missing job, reload attachment). A real HTTP test verifies active-job discovery and partial-error retention. All 140 Python tests and nine existing JavaScript assertions pass. A real browser started the authorized owned GitHub seed, reloaded during the job, reattached with controls locked, and backend completion was confirmed: 2.77 seconds, three fresh HTTP attempts, nine nodes, twelve edges, insufficient-evidence.

Unresolved: jobs are in server memory; this does not recover interrupted execution across process restart. Discovery quality remains bounded and is not established by these tests. The changed source ZIP is a repair snapshot; prior clean-install manifests describe their recorded engine hash and must not be read as validation of the changed build.
