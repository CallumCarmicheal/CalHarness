# Implement a Secure Server-Side JavaScript Computation Tool

> The request as the user gave it on 26 December 2026, for later. Only the headings were marked up. Nothing of it is built yet; the open work is in [TODO.md](TODO.md).

## 1. Objective and project context

We are developing a Python-based LLM harness with support for tool calling, asynchronous inference, queued messages and background conversations.

Users can queue messages on the server and disconnect their browser or device while the server continues processing their conversations.

We want to provide the LLM with a general-purpose JavaScript computation tool for:

- Mathematics and statistics.
- Numerical simulations.
- Algorithms.
- Data manipulation.
- JSON processing.
- Text transformations.
- Regular expressions.
- General-purpose computational tasks.

The tool must operate autonomously without requiring a connected client or manual approval for every computation.

We previously considered executing JavaScript inside a sandboxed client-side browser environment, but rejected that architecture because it would interfere with server-side message queues and unattended execution.

The chosen architecture is QuickJS-NG compiled to WebAssembly, executed through Wasmtime from Python, preferably inside a persistent, restricted Python worker process managed by the harness.

## 2. Selected technologies

Use the following existing projects:

QuickJS-RS:

https://github.com/langchain-ai/quickjs-rs

https://pypi.org/project/quickjs-rs/

Wasmtime Python:

https://github.com/bytecodealliance/wasmtime-py

https://bytecodealliance.github.io/wasmtime-py/

Wasmtime security documentation:

https://docs.wasmtime.dev/security.html

QuickJS-RS already provides QuickJS-NG compiled to WebAssembly and executed using Wasmtime. It includes Python bindings, JavaScript value conversion, context management and a bundled WASM binary.

We do not want to maintain our own QuickJS compilation toolchain unless genuinely necessary.

Do not introduce:

- Headless browsers.
- Node.js execution services.
- Docker requirements.
- External computation services.
- Browser extensions.
- Client-side execution dependencies.

The entire execution infrastructure should start and stop automatically with our existing Python application.

## 3. Existing research and verified prototype

A standalone feasibility prototype has already been successfully executed using:

- Python 3.12.16.
- QuickJS-RS 0.4.0.
- Wasmtime 51.0.0.
- Linux x86-64.
- AMD EPYC 9V74 processor.

The prototype modified only two Python files in QuickJS-RS:

- "_wasmtime.py"
- "_engine.py"

It successfully enabled Wasmtime fuel metering, epoch interruption and independent linear-memory limits without modifying or recompiling the bundled WASM binary.

If supplied, inspect "quickjs-wasmtime-feasibility.zip", which contains the experimental patch, benchmark scripts, security checks, raw results and reproduction instructions.

Verified results

The prototype successfully demonstrated:

- Correct JavaScript execution.
- Fuel-based termination of infinite loops.
- Fuel exhaustion that cannot be recovered from using guest JavaScript try/catch.
- QuickJS heap restrictions.
- Independent Wasmtime linear-memory restrictions.
- Stack overflow containment.
- QuickJS execution timeouts.
- Independent Wasmtime epoch interruption.
- State isolation between fresh contexts.
- Successful execution in fresh contexts following traps.
- Concurrent execution across two threads.
- Absence of common browser, network and process APIs.

One thousand successful fresh-context invocations completed in approximately 2.25 seconds, with resident memory increasing by approximately 684 KiB following garbage collection.

This was a short feasibility test and does not establish the absence of memory leaks or sandbox vulnerabilities.

Measured performance

Workload| Original QuickJS-RS| Fuel-enabled
Simple calculation| 2.36 ms| 1.40 ms
10,000 iterations| 3.69 ms| 3.16 ms
100,000 iterations| 13.63 ms| 29.69 ms
1,000,000 iterations| 140.24 ms| 210.33 ms
Sorting 10,000 numbers| 25.01 ms| 24.19 ms
JSON processing| 8.01 ms| 6.51 ms
Monte Carlo simulation| 47.89 ms| 58.04 ms

These are measured feasibility results, not guaranteed production performance figures. Host load affected timing variability.

Initial WASM compilation took approximately one second. Subsequent execution reused the compiled module.

Measured fuel consumption

Workload| Fuel consumed
Simple calculation| 2,022,477
10,000 iterations| 13,089,668
JSON processing| 23,310,003
100,000 iterations| 121,436,993
Sorting 10,000 numbers| 131,822,299
Monte Carlo simulation| 358,002,806
1,000,000 iterations| 1,358,943,934

An initial budget of 100 million fuel proved too restrictive. Use two billion fuel as the provisional default and make it configurable.

Fuel represents metered WebAssembly operations. It does not correspond directly to JavaScript instructions, native CPU instructions or milliseconds.

## 4. Investigate the existing codebase

Before implementing, inspect:

- Tool registration and execution architecture.
- Tool permission and approval mechanisms.
- Message queues and background inference.
- Python asynchronous execution and cancellation.
- Application startup and shutdown.
- Existing dependency management.
- Configuration and settings architecture.
- Existing frontend tool-call presentation.
- Project testing conventions.
- Supported operating systems and deployment methods.

Integrate with the existing architecture where possible.

Avoid unnecessary refactoring, separate services or duplicated infrastructure.

## 5. Execution architecture

Implement the following architecture:

Main Python Harness
│
├── Conversation Manager
├── Server-side Message Queue
├── Inference Engine
├── Tool Manager
│   │
│   └── run_javascript
│       │
│       └── Managed Sandbox Worker
│           │
│           └── Wasmtime
│               │
│               └── QuickJS-NG WASM
│                   │
│                   └── Untrusted JavaScript
│
└── Web Interface

The preferred worker is a lightweight, persistent Python process automatically managed by the main application.

It must not require users to manually start another application or configure a separate service.

The worker should initialise Wasmtime and compile the bundled QuickJS WASM module once.

For each invocation:

1. Validate the request and execution permissions.
2. Create a new Wasmtime Store.
3. Apply independent Wasmtime resource limits.
4. Instantiate the cached WASM module.
5. Initialise a fresh QuickJS runtime/context.
6. Execute the supplied JavaScript.
7. Extract and validate the result.
8. Destroy the context and Store.
9. Return the result to the harness.
10. Allow the LLM to continue generation.

Never reuse mutable guest contexts between invocations.

Reusing the immutable compiled WASM module is desirable.

A tool execution that traps, exceeds resource limits or encounters an unrecoverable exception must discard its entire guest instance.

## 6. Defence-in-depth security model

Treat all generated JavaScript as untrusted, including code generated by local models.

The architecture should provide three independent layers of protection.

Layer 1 — QuickJS-NG

Provide a restricted JavaScript computational environment.

Allow ordinary language functionality such as:

- Math.
- JSON.
- Arrays and objects.
- BigInt.
- Map and Set.
- Regular expressions.
- Typed arrays.
- User-defined functions.
- Controlled output functions.

Do not expose filesystem, networking, subprocesses, application internals or Python functionality.

Layer 2 — Wasmtime

Execute QuickJS entirely inside WebAssembly.

Use Wasmtime to enforce:

- Independent linear-memory restrictions.
- Fuel metering.
- Independent execution deadlines.
- Instance, memory and table limits.
- Restricted host imports.
- Fresh instance creation.
- Trap handling.

A vulnerability in QuickJS should ordinarily remain confined to the Wasmtime memory boundary, assuming the runtime and host integrations are correct.

Layer 3 — Worker process

Use a managed worker process to provide additional crash containment, independent termination and resource management.

Where supported, restrict the worker's operating-system permissions, filesystem visibility, credentials, network access and resource consumption.

A separate process running under the same unrestricted account is not, by itself, an OS security sandbox.

Do not inherit application credentials unnecessarily. Prefer an explicit, minimal worker environment and safe process creation.

Investigate platform-appropriate restrictions for Windows and Linux, report what can actually be enforced, and never silently represent an unrestricted process as an OS sandbox.

Make the distinction between WASM isolation and OS-level isolation clear in documentation and configuration.

## 7. Explicitly prohibited capabilities

The guest JavaScript environment must not have access to:

- Host filesystem.
- Network requests.
- WebSockets.
- Environment variables.
- Application API keys.
- Authentication credentials.
- Database access.
- Shell commands.
- Subprocess creation.
- Arbitrary Python callbacks.
- Other LLM tools.
- External module loading.
- Package installation.
- Browser APIs.
- Host application objects.
- Shared application memory.
- Persistent guest state.
- Untrusted WASM binaries.
- Untrusted precompiled QuickJS bytecode.
- Untrusted VM snapshots.

Do not enable TypeScript transformations, arbitrary module loaders, snapshot restoration or other unnecessary execution features.

Never execute model-supplied source through Python "exec()", "eval()", native QuickJS bindings, unrestricted Node.js or an alternative runtime as a fallback.

Use a fixed, trusted, version-pinned WASM binary.

Audit the actual WASM imports and host bridge. Only provide the minimum imports required by the trusted runtime.

Do not inherit filesystem directories, environment variables, network capabilities, stdin, stdout or stderr indiscriminately through WASI.

Fail closed if the required sandbox restrictions cannot be established.

## 8. Wasmtime integration and dependency management

Verify whether the current QuickJS-RS release exposes the desired Wasmtime configuration publicly.

If it does not, implement a minimal, maintainable extension of its existing Python-side integration.

The prototype demonstrated the following configuration pattern:

config = wasmtime.Config()

config.consume_fuel = True
config.epoch_interruption = True

engine = wasmtime.Engine(config)

The Engine must be configured before compiling the WASM module.

Each Store must receive resource limits before instantiating the module.

For example:

store = wasmtime.Store(engine)

store.set_limits(
    memory_size=64 * 1024 * 1024,
    instances=1,
    memories=1,
    tables=2,
    table_elements=10000
)

store.set_fuel(2_000_000_000)

Set the appropriate epoch deadline and implement a real mechanism that periodically increments the shared Engine's epoch.

Epoch deadlines are relative engine ticks, not seconds.

The experimental prototype used an explicit one-shot epoch increment for testing. A production implementation must provide a correct continuous ticking or equivalent deadline mechanism.

Account for multiple Stores sharing one Engine and avoid cancellation mechanisms that inadvertently terminate unrelated jobs.

The verified QuickJS-RS 0.4.0 public API uses:

from quickjs_rs import Runtime

with Runtime(memory_limit=32 * 1024 * 1024) as runtime:
    with runtime.new_context(timeout=5.0) as ctx:
        result = ctx.eval(code)

Verify APIs against the actual installed dependency version.

Do not silently modify packages installed in the user's environment as an undocumented one-off change.

If an upstream patch is required:

- Pin compatible dependency versions.
- Maintain the patch in version control.
- Implement a reproducible installation or patching process.
- Verify that the expected upstream source is present before applying it.
- Fail clearly when the upstream implementation changes incompatibly.
- Include automated compatibility tests.
- Keep the modifications small enough to maintain across future updates.

Where appropriate, investigate contributing the improvements upstream.

## 9. Resource limits

Use the following initial configurable defaults:

javascript_sandbox:
  enabled: true
  auto_approve: true

  runtime:
    engine: quickjs-ng
    backend: wasmtime
    execution_mode: managed_worker
    reuse_compiled_module: true
    reuse_context: false

  limits:
    quickjs_heap_mb: 32
    wasm_linear_memory_mb: 64
    fuel: 2000000000
    execution_timeout_ms: 5000
    request_timeout_ms: 7000
    max_source_bytes: 65536
    max_output_bytes: 65536
    max_console_lines: 200
    max_concurrent_executions: 2
    max_executions_per_turn: 10

  capabilities:
    filesystem: false
    network: false
    environment: false
    host_callbacks: false
    external_modules: false
    persistent_state: false
    snapshots: false
    untrusted_bytecode: false

Adapt this configuration to existing project conventions.

The limits should be enforced at multiple levels:

- QuickJS internal heap restrictions.
- Independent Wasmtime linear-memory restrictions.
- Wasmtime fuel metering.
- QuickJS execution timeout.
- Wasmtime epoch interruption.
- Parent-process request deadline.
- Worker termination and restart when necessary.
- Per-user, per-conversation or global concurrency and execution budgets as appropriate.

Wasmtime linear-memory restrictions do not limit the entire Python worker's resident memory. Apply separate process resource restrictions where supported.

Fuel does not cover time spent inside arbitrary native host functions. Avoid exposing those functions to generated code.

Do not allow the LLM to modify these settings or request unlimited resources.

## 10. LLM tool registration

Register a tool named "run_javascript".

Suggested tool definition:

{
  "name": "run_javascript",
  "description": "Execute JavaScript inside an isolated computational sandbox. Supports mathematics, statistics, algorithms, arrays, JSON, regular expressions and text processing. Use console.log() or print() to produce output. The final evaluated expression is returned when available. Network, filesystem, operating system, browser and other tool access are unavailable. Each execution starts in a fresh environment with bounded computational resources.",
  "parameters": {
    "type": "object",
    "properties": {
      "code": {
        "type": "string",
        "description": "JavaScript source code to execute."
      }
    },
    "required": ["code"],
    "additionalProperties": false
  }
}

Adapt this to the existing tool schema.

The tool must be callable by local models and remote OpenAI-compatible inference providers through our ordinary tool-calling infrastructure.

The LLM should not need to know implementation details about QuickJS or Wasmtime.

## 11. Automatic tool approval

Classify "run_javascript" as a restricted computational tool without authorised external side effects.

Automatic approval should be enabled by default when:

- The tool is enabled.
- The sandbox has successfully initialised.
- Required isolation and resource restrictions are active.
- The user has not overridden tool permissions.

Individual mathematical calculations should not require manual confirmation.

Respect existing global tool restrictions and explicit user overrides.

This automatic approval applies exclusively to the restricted JavaScript computation tool. It must not grant approval to shell execution, arbitrary code interpreters, host APIs or future capabilities.

If the sandbox fails to initialise or validate, mark the tool unavailable and return an appropriate error.

Unattended execution must never wait indefinitely for approval or attempt unrestricted execution.

## 12. Output handling

Support:

- "console.log()"
- "console.info()"
- "console.warn()"
- "console.error()"
- "print()"
- Final evaluated expression.

Where practical, implement output collection entirely within the guest environment using a bounded buffer.

Avoid a Python host callback for every console statement.

Enforce output limits before copying potentially large values into Python.

Apply a shared output budget to:

- Standard output.
- Standard error.
- Final result.
- Error messages.
- Serialisation.

Treat guest getters, proxies, custom serialisation functions and object conversions as potentially executable untrusted code.

Keep extraction and serialisation within the execution budget.

Do not use unrestricted Python deserialisation mechanisms, such as pickle, for untrusted worker responses.

Use a bounded, validated data-only IPC protocol.

Successful response example:

{
  "success": true,
  "result": 144,
  "stdout": ["Calculation complete"],
  "stderr": [],
  "execution_time_ms": 2,
  "fuel_consumed": 2022477,
  "truncated": false
}

Failure example:

{
  "success": false,
  "error": {
    "type": "FuelExhausted",
    "message": "The computation exceeded its permitted instruction budget."
  },
  "stdout": [],
  "stderr": []
}

Handle:

- Syntax errors.
- JavaScript runtime exceptions.
- Fuel exhaustion.
- QuickJS timeouts.
- Wasmtime interruption.
- Heap and linear-memory exhaustion.
- Stack overflow.
- Unsupported result types.
- Circular references.
- BigInt without silent precision loss.
- NaN and Infinity.
- Output truncation.
- Worker crashes.
- Cancellation.
- IPC failures.

Do not expose internal server exceptions, credentials, paths or stack traces unnecessarily to the model.

Return useful sanitised errors so the LLM can correct its computation.

Prevent unlimited automatic retries from circumventing execution budgets.

## 13. Asynchronous execution and message queues

This is a critical requirement.

The Python server must continue processing queued conversations even when:

- The browser is closed.
- The user disconnects.
- The user's device is shut down.
- No frontend client is connected.
- A scheduled background task invokes the tool.
- Multiple conversations are queued.

The sandbox must not depend on a WebSocket, browser worker or active frontend session.

Do not block the main Python event loop during CPU-bound execution.

Integrate with the existing asynchronous tool manager using bounded worker concurrency.

Each execution must have a unique request ID associated with its originating conversation and tool call.

Correctly handle:

- Concurrent conversations.
- Request cancellation.
- Server shutdown.
- Worker shutdown.
- Worker crashes.
- Late or duplicate responses.
- Per-request deadlines.
- Hung executions.
- Worker restart and recovery.

A browser disconnection must not cancel an otherwise valid queued conversation.

Explicit conversation or tool cancellation must propagate to the execution infrastructure.

If forced worker termination also affects other assigned jobs, resolve those jobs with appropriate errors or controlled retry behaviour.

## 14. Frontend integration

Use the existing tool-call presentation system.

Where appropriate, display:

- Executed JavaScript source.
- Execution status.
- Standard output.
- Returned result.
- Execution duration.
- Fuel consumed.
- Truncation notices.
- Errors.

Provide configurable sandbox settings through the existing settings interface, where appropriate.

Useful settings include:

- Enable or disable the tool.
- Automatic approval.
- Execution timeout.
- Fuel budget.
- Guest memory limit.
- Concurrent execution limit.
- Maximum output size.

Apply reasonable administrator-controlled bounds to configurable resource limits.

The frontend should simply render server-side execution information. No JavaScript sandbox or worker is required inside Floorp or Chrome.

Never render guest-generated output as trusted HTML.

Avoid unnecessary frontend redesign.

## 15. Worker lifecycle and performance

Compile the trusted WASM module once during worker startup or lazy initialisation.

Cache the compiled module in memory.

Do not recompile the module for every tool call.

Create a fresh Store and guest context for every invocation.

Measure:

- Cold initialisation time.
- Warm context creation.
- Simple computation latency.
- Fuel-enabled versus unmetered performance.
- Memory usage.
- Worker startup and restart overhead.
- Concurrent execution performance.
- Resource reclamation over repeated executions.

Do not introduce context pooling unless benchmarking establishes a meaningful need and complete state isolation can still be guaranteed.

A persistent worker should be lightweight while idle.

## 16. Required testing

Create automated tests and verify actual behaviour.

Include the following:

Functional tests

- Basic arithmetic.
- Floating-point calculations.
- BigInt calculations.
- Statistics.
- Array processing.
- Sorting.
- JSON parsing and serialisation.
- String processing.
- Regular expressions.
- Standard output capture.
- Final-expression return values.
- Structured error handling.

Isolation tests

- Guest cannot access host networking.
- Guest cannot access the filesystem.
- Guest cannot access environment variables.
- Guest cannot access Python functions.
- Guest cannot access application credentials.
- Guest cannot invoke other tools.
- External module loading is unavailable.
- State does not survive across invocations.
- Concurrent contexts remain isolated.
- Untrusted bytecode and snapshots are rejected.
- Unexpected or unsafe IPC data is rejected.

Resource tests

- Infinite loops terminate through fuel exhaustion.
- Guest try/catch cannot suppress Wasmtime fuel traps.
- QuickJS heap restrictions work.
- Wasmtime linear-memory restrictions work independently.
- Stack exhaustion produces a controlled failure.
- QuickJS timeouts work.
- Independent Wasmtime epoch interruption works.
- Output limits are enforced.
- Serialisation is bounded.
- Cancellation works.
- Worker termination and restart work.
- Fresh contexts recover after traps.
- Thousands of repeated invocations reclaim resources.
- The main Python event loop remains responsive.
- Concurrent operations do not interfere with each other's deadlines.

Queue integration tests

- Queue a conversation requiring computation.
- Disconnect the frontend.
- Verify that the LLM invokes the sandbox tool.
- Verify that the result is returned to the LLM.
- Verify that inference continues and completes.
- Reconnect the frontend and verify that persisted tool results and final responses are displayed correctly.

Test on available operating systems. Explicitly report any platform that could not be tested.

Passing these tests establishes functional feasibility, but does not justify claiming that the sandbox is impossible to escape.

## 17. Git and maintainability

Keep the implementation modular and reviewable.

Use logical Git commits separating:

1. Dependency integration and reproducible QuickJS-RS modifications.
2. Wasmtime configuration and resource limits.
3. Managed worker lifecycle and IPC.
4. LLM tool registration and permission integration.
5. Frontend settings and presentation.
6. Tests, benchmarks and documentation.

Follow existing repository conventions for commits and dependency management.

Avoid unrelated changes to the application.

Do not leave undocumented modifications in third-party packages.

## 18. Final deliverables

Implement the feature fully and provide:

- Integrated server-side JavaScript computation tool.
- Secure QuickJS-NG/Wasmtime configuration.
- Configurable fuel and resource limits.
- Managed execution worker.
- Background queue compatibility.
- Automatic tool approval support.
- Frontend presentation and relevant settings.
- Reproducible dependency modifications, if required.
- Automated tests.
- Performance benchmarks.
- Architecture and security documentation.
- Known limitations and remaining risks.

The preferred final result is a production-quality, lightweight computation tool that works independently of browser connectivity, executes code only within a bounded WebAssembly environment, and integrates seamlessly with our existing Python LLM harness.

Do not merely produce a proposal. Inspect the project, implement the feature, run the available tests and report the actual results.

Treat the existing feasibility experiment as a starting point, not as a completed production security audit.
