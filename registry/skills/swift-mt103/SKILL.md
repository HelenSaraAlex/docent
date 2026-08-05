---
name: swift-mt103
description: Load this skill when implementing broker-neutral MQ transport, async message polling, FSM entry points, and Redis keyspace event handling for the RISE Engine Phase 2 async flow system.
domain: swift-mt103
type: knowledge
source_document: Async Mq Worker.Task Breakdown
version: 2
---

# Swift-MT103: Broker-Neutral MQ Transport & AsyncFlowWorker

## Domain Overview

The RISE Engine Phase 2 async extension requires a broker-neutral MQ abstraction layer (`IMqTransport`) with IBM MQ concrete implementation (`IbmMqTransport`), a connection-pooling factory (`IMqTransportFactory`), an in-memory routing table (`IRoutingTableService`), and a background polling worker (`AsyncFlowWorker : BackgroundService`) that drives MQ-initiated async flow processing without coupling the core engine to IBM MQ SDK types. FSM entry points (`ICorrelationEngine`, `FlowStateMachineService`) are stubbed in this work item to enable end-to-end compilation; Redis keyspace events (`session-timeout:*`, `step-delay:*:*`) are subscribed by `CacheInvalidationListenerService` to fire time-driven FSM transitions. Local development uses Docker with IBM MQ container, pre-created queues, and engine-to-broker environment variables.

## Key Concepts

### Broker-Neutral Transport Abstraction (§ Summary > Tasks > Task 2)

`IMqTransport` defines the contract with zero IBM MQ SDK types in `Rise.Contracts/Transport/`:
- `Task ConnectAsync(string host, int port, string channel, string queueManager, string? username, byte[]? password, CancellationToken ct)` — establishes broker connection
- `Task<ReceivedMessage?> TryReceiveFromQueueAsync(string queueName, int waitMs, CancellationToken ct)` — polls queue with timeout; returns `null` on `MQRC_NO_MSG_AVAILABLE`
- `Task WriteAsync(string queueName, string body, byte[]? correlationId, CancellationToken ct)` — publishes message; returns broker-assigned `MessageId` (byte[]) for relay storage
- `Task CommitAsync(CancellationToken ct)` — transactional commit
- `Task BackoutAsync(CancellationToken ct)` — transactional backout
- `ValueTask DisposeAsync()` — resource cleanup

`ReceivedMessage` record carries `byte[] MessageId`, `string Body`, `string? ReplyToQueueName`, `byte[]? CorrelationId`, `int BackoutCount`.

### IBM MQ Concrete Implementation (§ Summary > Tasks > Task 3)

`IbmMqTransport` in `Rise.Infrastructure/Transport/` adapts IBM MQ SDK (`IBMXMSDotnetClient` NuGet, added to `Rise.Infrastructure.csproj` only):
- `ConnectAsync` establishes `MQQueueManager` via `MQEnvironment` channel definition
- `TryReceiveFromQueueAsync` opens queue with `MQOO_INPUT_SHARED | MQOO_FAIL_IF_QUIESCING`, calls `Get(msg, gmo)` with `MQC.MQGMO_WAIT` and `WaitInterval = waitMs`, returns `null` on no message available, populates `ReceivedMessage` from `MQMessage` fields (MessageId, CorrelationId, BackoutCount, UTF-8 body, ReplyToQueueName)
- `WriteAsync` opens queue with `MQOO_OUTPUT`, sets `CorrelationId` on `MQMessage` if provided, calls `Put(msg, pmo)`, returns `msg.MessageId` (broker writes it in-place after `Put`)
- Queue handles are cached in `Dictionary<string, MQQueue>` to avoid reopening on every receive cycle
- `CommitAsync`/`BackoutAsync` delegate to `QueueManager.Commit()`/`QueueManager.Backout()`

### Connection-Pooling Factory (§ Summary > Tasks > Task 3)

`IMqTransportFactory` (contract in `Rise.Contracts/Transport/`) exposes `IMqTransport GetOrCreate(string host, int port, string queueManager)` — returns a thread-safe, connection-cached transport for the given broker endpoint tuple.

`MqTransportFactory` in `Rise.Infrastructure/Transport/` uses internal `ConcurrentDictionary<string, IMqTransport>` keyed by `$"{host}:{port}:{queueManager}"`. `GetOrCreate` is thread-safe via `GetOrAdd` with factory delegate. Does not call `ConnectAsync` — caller (`AsyncFlowWorker`) calls it explicitly during startup.

### Broker-Type Discrimination (§ Summary > Tasks > Task 1)

`TransportMqDetail.BrokerTypeCode` (string, default `"IBM_MQ"`, mapped to varchar(50) NOT NULL in EF configuration) enables future broker implementations (e.g., AMQP/Red Hat AMQ registered by adding a new `IMqTransport` implementation). `ServiceConfiguration.FlowDefinitionId` (long nullable FK to FlowDefinition) enables HTTP entry point to detect async-flow-enabled configurations and route to `StartAsync` instead of synchronous flow.

### Routing Table Service (§ Summary > Tasks > Task 4)

`IRoutingTableService` interface in `Rise.Contracts/Transport/` exposes:
- `Task BuildAsync(CancellationToken ct)` — loads all active inbound queue entries into in-memory routing table
- `Task RefreshAsync(int transportId, CancellationToken ct)` — updates single transport's entries
- `bool TryGetContext(string inboundQueueName, out ServiceConfigContext? context)` — lookup by queue name
- `IEnumerable<ServiceConfigContext> AllContexts { get; }` — iterate all active inbound queue entries

`ServiceConfigContext` immutable record in `Rise.Contracts/Transport/` carries `int SvcConfigId`, `int TransportId`, `string Host`, `int Port`, `string Channel`, `string QueueManager`, `string InboundQueue`, `string? OutboundQueue`, `string BrokerTypeCode`, `long? FlowDefinitionId`.

`RoutingTableServiceStub` in `Rise.Infrastructure/Transport/` (placeholder until full DB-backed implementation in deferred RoutingTableService Work Item) logs and returns for `BuildAsync`/`RefreshAsync`, always returns `false` for `TryGetContext`, returns `Enumerable.Empty<ServiceConfigContext>()` for `AllContexts`. Registered as singleton in `RegisterInfrastructureServices.cs`.

### Correlation Engine Stub (§ Summary > Tasks > Task 5)

`ICorrelationEngine` interface exposes `Task<CorrelationResult> ResolveAsync(ReceivedMessage message, ServiceConfigContext context, CancellationToken ct)`.

`CorrelationResult` record carries `bool IsNewSession`, `Guid FlowInstanceId`, `string CorrelationId`.

`CorrelationEngineStub` (stub in `Rise.Engine.Application/Services/` or `Rise.Contracts/Transport/`) always returns `IsNewSession = true` with a new `Guid` (sufficient for `AsyncFlowWorker` to route to `StartAsync`). Registered as scoped in `RegisterApplicationServices.cs` with `// STUB — replace with full implementation in Phase 2 FSM Work Item`.

### Flow State Machine Service Stub (§ Summary > Tasks > Task 5)

`FlowStateMachineService` in `Rise.Engine.Application/Services/` exposes stub methods:
- `Task StartAsync(ReceivedMessage message, ServiceConfigContext context, CorrelationResult correlation, CancellationToken ct)` — logs and returns `Task.CompletedTask`
- `Task AdvanceAsync(Guid flowInstanceId, ReceivedMessage message, ServiceConfigContext context, CancellationToken ct)` — logs and returns `Task.CompletedTask`
- `Task ApplyTimeoutAsync(Guid instanceId, CancellationToken ct)` — logs and returns (called on `session-timeout:{guid}` Redis expiry)
- `Task ApplyStepDelayExpiredAsync(Guid instanceId, string stepCode, CancellationToken ct)` — logs and returns (called on `step-delay:{guid}:{stepCode}` Redis expiry)

Registered as scoped in `RegisterApplicationServices.cs` with stub marker.

### Async Message Polling Worker (§ Summary > Tasks > Task 6)

`AsyncFlowWorker : BackgroundService` sealed class in `Rise.Infrastructure/Transport/`:

**Startup sequence:**
1. Inject `IRoutingTableService`, `IMqTransportFactory`, `IServiceScopeFactory`, `ILogger<AsyncFlowWorker>`, `IOptions<AsyncFlowWorkerOptions>`
2. `await _routingTableService.BuildAsync(ct)` — load routing table
3. Group `ServiceConfigContext` entries by `(Host, Port, QueueManager)`
4. For each unique broker: `var transport = _factory.GetOrCreate(host, port, queueManager); await transport.ConnectAsync(host, port, context.Channel, context.QueueManager, username, passwordBytes, ct)`

**Poll loop:**
```
while (!ct.IsCancellationRequested)
  foreach (var ctx in _routingTableService.AllContexts)
    var msg = await transport.TryReceiveFromQueueAsync(ctx.InboundQueue, options.PollWaitMs, ct)
    if (msg == null) continue
    
    // Poison guard: BackoutCount >= 5 → dead-letter + Commit
    if (msg.BackoutCount >= options.PoisonMessageThreshold)
      await transport.WriteAsync($"{queueName}{options.DeadLetterQueueSuffix}", msg.Body, msg.CorrelationId, ct)
      await transport.CommitAsync(ct)
      continue
    
    // Scoped FSM processing
    using var scope = _serviceScopeFactory.CreateScope()
    var engine = scope.ServiceProvider.GetRequiredService<ICorrelationEngine>()
    var fsm = scope.ServiceProvider.GetRequiredService<FlowStateMachineService>()
    try
      var correlation = await engine.ResolveAsync(msg, ctx, ct)
      if (correlation.IsNewSession)
        await fsm.StartAsync(msg, ctx, correlation, ct)
      else
        await fsm.AdvanceAsync(correlation.FlowInstanceId, msg, ctx, ct)
      await transport.CommitAsync(ct)
    catch (Exception ex)
      await transport.BackoutAsync(ct)
      _logger.LogError(ex, ...)
      continue
```

`AsyncFlowWorkerOptions` in `Rise.Infrastructure/Transport/` carries `int PollWaitMs = 100`, `int PoisonMessageThreshold = 5`, `string DeadLetterQueueSuffix = ".DEAD"`. Registered as `IHostedService` in `Program.cs` or `RegisterApplicationServices.cs`; options bound from `appsettings.json` section `"AsyncFlowWorker"`.

### Redis Keyspace Event Subscription (§ Summary > Tasks > Task 7)

`CacheInvalidationListenerService` in `Rise.Infrastructure/Caching/` extends `ExecuteAsync` to subscribe to `__keyevent@0__:expired` channel after existing config invalidation subscriptions:
- On `session-timeout:{instanceId}` expiry: resolve `FlowStateMachineService` from new scope; call `await fsm.ApplyTimeoutAsync(Guid.Parse(instanceId), ct)`
- On `step-delay:{instanceId}:{stepCode}` expiry: call `await fsm.ApplyStepDelayExpiredAsync(Guid.Parse(instanceId), stepCode, ct)`

Inject `IServiceScopeFactory` to resolve `FlowStateMachineService` per event. Dispatch from synchronous keyspace callback via `Task.Run`. Requires Redis configuration: `notify-keyspace-events Ex` (documented in local dev README; set via `CONFIG SET` in docker entrypoint or `redis.conf`).

### ServiceConfigSnapshot Extension (§ Summary > Tasks > Task 1)

`ServiceConfigSnapshot` record in `Rise.Contracts/PipelineContext/` adds `long? FlowDefinitionId` property.

`ServiceConfigurationReadRepository._snapshotQuery` extends projection to include `FlowDefinitionId` from `sc.FlowDefinitionId`.

`CacheWarmingService.WarmResolverKeysAsync` extends snapshot construction to include the new field.

## Terminology

| Term | Definition |
|------|-----------|
| `IMqTransport` | Broker-neutral contract for MQ operations (Connect, TryReceiveFromQueue, WriteAsync, Commit, Backout, DisposeAsync); lives in `Rise.Contracts/Transport/` with zero SDK references. |
| `IbmMqTransport` | IBM MQ concrete implementation of `IMqTransport` using `IBMXMSDotnetClient` NuGet; only file in solution that references IBM MQ SDK types. |
| `IMqTransportFactory` | Contract for thread-safe, connection-cached transport pooling keyed by `(host, port, queueManager)` tuple. |
| `MqTransportFactory` | Thread-safe factory using `ConcurrentDictionary` to pool one `IMqTransport` per broker endpoint; `GetOrAdd` ensures concurrent calls with same key return same instance. |
| `ReceivedMessage` | Record carrying `MessageId` (byte[]), `Body` (string), `ReplyToQueueName?` (string), `CorrelationId?` (byte[]), `BackoutCount` (int). |
| `IRoutingTableService` | Contract for building/refreshing in-memory routing table and querying entries by inbound queue name or iterating all contexts. |
| `ServiceConfigContext` | Immutable record carrying broker endpoint details (`Host`, `Port`, `Channel`, `QueueManager`), queue names (`InboundQueue`, `OutboundQueue?`), broker type (`BrokerTypeCode`), and optional flow definition ID (`FlowDefinitionId?`). |
| `RoutingTableServiceStub` | Placeholder implementation of `IRoutingTableService` that logs and returns empty/false; deferred to full DB-backed RoutingTableService Work Item. |
| `ICorrelationEngine` | Contract for resolving received messages to session correlation (`IsNewSession`, `FlowInstanceId`, `CorrelationId`). |
| `CorrelationResult` | Record carrying `bool IsNewSession`, `Guid FlowInstanceId`, `string CorrelationId`. |
| `CorrelationEngineStub` | Stub implementation that always returns `IsNewSession = true` with new `Guid`; routes all messages to `StartAsync`. |
| `FlowStateMachineService` | Service exposing FSM entry points: `StartAsync` (new session), `AdvanceAsync` (continuing session), `ApplyTimeoutAsync` (session TTL expiry), `ApplyStepDelayExpiredAsync` (step delay expiry); stubbed in Phase 2. |
| `AsyncFlowWorker` | `BackgroundService` singleton that polls all active inbound MQ queues, applies poison guard, correlates messages, routes through FSM stubs, commits/backsout transactionally, and handles exceptions per-message without crashing. |
| `AsyncFlowWorkerOptions` | Configuration record: `PollWaitMs` (default 100), `PoisonMessageThreshold` (default 5), `DeadLetterQueueSuffix` (default ".DEAD"). |
| `BrokerTypeCode` | String column on `TransportMqDetail` (default `"IBM_MQ"`, varchar 50) enabling future broker implementations. |
| `FlowDefinitionId` | Nullable long FK on `ServiceConfiguration` and `ServiceConfigSnapshot` enabling HTTP entry point to detect async-flow configurations and route to MQ polling. |
| `Poison message` | Message with `BackoutCount >= PoisonMessageThreshold` (default 5); dead-lettered to `{queueName}.DEAD` and committed (not requeued infinitely). |
| `Keyspace event` | Redis TTL expiry event on key matching `session-timeout:*` or `step-delay:*:*` pattern; subscribed via `__keyevent@0__:expired` channel. |

## Workflows

### Task 1: Add Domain Fields & Snapshot Extension

1. **Domain entity updates:**
   - Add `public string BrokerTypeCode { get; set; } = "IBM_MQ";` to `Rise.Domain/Entities/TransportMqDetail.cs`
   - Add `public long? FlowDefinitionId { get; set; }` and EF navigation property `public FlowDefinition? FlowDefinition` to `Rise.Domain/Entities/ServiceConfiguration.cs`

2. **EF configuration updates:**
   - Map `BrokerTypeCode` in `Rise.Infrastructure/Configurations/TransportMqDetailConfiguration.cs` (varchar 50, NOT NULL, default `'IBM_MQ'`)
   - Map `FlowDefinitionId` FK (nullable) in `Rise.Infrastructure/Configurations/ServiceConfigurationConfiguration.cs`

3. **Snapshot record update:**
   - Add `long? FlowDefinitionId` property to `Rise.Contracts/PipelineContext/ServiceConfigSnapshot.cs` record

4. **Read repository updates:**
   - Extend `_snapshotQuery` compiled query in `Rise.Infrastructure/Repositories/Read/ServiceConfigurationReadRepository.cs` to project `FlowDefinitionId` from `sc.FlowDefinitionId`
   - Update `CacheWarmingService.WarmResolverKeysAsync` snapshot construction to include `FlowDefinitionId`

5. **Database (manual for local dev):**
   - Apply ALTER TABLE statements before engine startup:
     ```sql
     ALTER TABLE TransportMqDetail ADD BrokerTypeCode VARCHAR(50) NOT NULL DEFAULT 'IBM_MQ';
     ALTER TABLE ServiceConfiguration ADD FlowDefinitionId BIGINT NULL;
     ```
   - DACPAC update in separate database repo is developer responsibility.

### Task 2: Define Transport Contracts

1. **Create `Rise.Contracts/Transport/IMqTransport.cs`:**
   - Define interface with methods: `ConnectAsync`, `TryReceiveFromQueueAsync`, `WriteAsync` (returns broker-assigned `MessageId`), `CommitAsync`, `BackoutAsync`, `DisposeAsync`
   - Zero IBM MQ SDK references

2. **Create `Rise.Contracts/Transport/ReceivedMessage.cs`:**
   - Record with fields: `byte[] MessageId`, `string Body`, `string? ReplyToQueueName`, `byte[]? CorrelationId`, `int BackoutCount`

3. **Create `Rise.Contracts/Transport/IMqTransportFactory.cs`:**
   - Interface with method: `IMqTransport GetOrCreate(string host, int port, string queueManager)`
   - Enforce thread-safe, connection-cached return per endpoint tuple

### Task 3: Implement IBM MQ Concrete Transport

1. **Add NuGet reference:**
   - `<PackageReference Include="IBMXMSDotnetClient" Version="..." />` to `Rise.Infrastructure.csproj` only

2. **Create `Rise.Infrastructure/Transport/IbmMqTransport.cs`:**
   - Implement `IMqTransport` using `MQQueueManager`, `MQMessage`, `MQGetMessageOptions` from IBM MQ SDK
   - `ConnectAsync`: establish `MQQueueManager` connection via `MQEnvironment` channel definition; store instance
   - `TryReceiveFromQueueAsync`: open queue with `MQOO_INPUT_SHARED | MQOO_FAIL_IF_QUIESCING`; `Get(msg, gmo)` with `MQGMO_WAIT` and `WaitInterval = waitMs`; return `null` on `MQRC_NO_MSG_AVAILABLE`; populate `ReceivedMessage`
   - `WriteAsync`: open queue with `MQOO_OUTPUT`; set `CorrelationId` if provided; `Put(msg, pmo)`; return broker-assigned `msg.MessageId`
   - `CommitAsync`/`BackoutAsync`: delegate to `QueueManager.Commit()`/`QueueManager.Backout()`
   - `DisposeAsync`: close queue handles, disconnect `QueueManager`
   - Cache queue handles in `Dictionary<string, MQQueue>` to avoid reopening per receive cycle

3. **Create `Rise.Infrastructure/Transport/MqTransportFactory.cs`:**
   - Implement `IMqTransportFactory`
   - Internal `ConcurrentDictionary<string, IMqTransport>` keyed by `$"{host}:{port}:{queueManager}"`
   - `GetOrCreate` uses `GetOrAdd` with factory delegate (thread-safe)
   - Does not call `ConnectAsync` — caller invokes it explicitly during startup

### Task 4: Define Routing Table Service & Stubs

1. **Create `Rise.Contracts/Transport/IRoutingTableService.cs`:**
   - Interface with: `Task BuildAsync(CancellationToken ct)`, `Task RefreshAsync(int transportId, CancellationToken ct)`, `bool TryGetContext(string inboundQueueName, out ServiceConfigContext? context)`, `IEnumerable<ServiceConfigContext> AllContexts { get; }`

2. **Create `Rise.Contracts/Transport/ServiceConfigContext.cs`:**
   - Immutable record: `int SvcConfigId`, `int TransportId`, `string Host`, `int Port`, `string Channel`, `string QueueManager`, `string InboundQueue`, `string? OutboundQueue`, `string BrokerTypeCode`, `long? FlowDefinitionId`

3. **Create `Rise.Infrastructure/Transport/RoutingTableServiceStub.cs`:**
   - Stub implementing `IRoutingTableService`
   - `BuildAsync`/`RefreshAsync`: log and return `Task.CompletedTask`
   - `TryGetContext`: return `false`
   - `AllContexts`: return `Enumerable.Empty<ServiceConfigContext>()`
   - Mark with `// STUB — replace with full implementation in RoutingTableService Work Item`

4. **Register stub in `Rise.Infrastructure/DependencyInjection/RegisterInfrastructureServices.cs`:**
   - `services.AddSingleton<IRoutingTableService, RoutingTableServiceStub>();`

### Task 5: Add FSM Stubs

1. **Create `Rise.Contracts/Transport/ICorrelationEngine.cs` (or `Rise.Engine.Application/Interfaces/ICorrelationEngine.cs`):**
   - Interface: `Task<CorrelationResult> ResolveAsync(ReceivedMessage message, ServiceConfigContext context, CancellationToken ct)`

2. **Create `Rise.Contracts/Transport/CorrelationResult.cs`:**
   - Record: `bool IsNewSession`, `Guid FlowInstanceId`, `string CorrelationId`

3. **Create `Rise.Engine.Application/Services/CorrelationEngineStub.cs`:**
   - Stub implementing `ICorrelationEngine`
   - Always return `IsNewSession = true` with new `Guid` (routes all messages to `StartAsync`)

4. **Extend `Rise.Engine.Application/Services/FlowStateMachineService.cs`:**
   - Add stub methods: `Task StartAsync(ReceivedMessage message, ServiceConfigContext context, CorrelationResult correlation, CancellationToken ct)`, `Task AdvanceAsync(Guid flowInstanceId, ReceivedMessage message, ServiceConfigContext context, CancellationToken ct)`, `Task ApplyTimeoutAsync(Guid instanceId, CancellationToken ct)`, `Task ApplyStepDelayExpiredAsync(Guid instanceId, string stepCode, CancellationToken ct)`
   - All log and return `Task.CompletedTask`

5. **Register in `Rise.Engine.Application/DependencyInjection/RegisterApplicationServices.cs`:**
   - `services.AddScoped<ICorrelationEngine, CorrelationEngineStub>();`
   - `services.AddScoped<FlowStateMachineService>();`
   - Mark with `// STUB — replace with full implementation in Phase 2 FSM Work Item`

### Task 6: Implement AsyncFlowWorker

1. **Create `Rise.Infrastructure/Transport/AsyncFlowWorkerOptions.cs`:**
   - Record: `int PollWaitMs = 100`, `int PoisonMessageThreshold = 5`, `string DeadLetterQueueSuffix = ".DEAD"`

2. **Create `Rise.Infrastructure/Transport/AsyncFlowWorker.cs`:**
   - Sealed `BackgroundService` subclass
   - Constructor: inject `IRoutingTableService`, `IMqTransportFactory`, `IServiceScopeFactory`, `ILogger<AsyncFlowWorker>`, `IOptions<AsyncFlowWorkerOptions>`
   - `ExecuteAsync` startup: `await _routingTableService.BuildAsync(ct)`; group `ServiceConfigContext` by `(Host, Port, QueueManager)`; for each broker: `var transport = _factory.GetOrCreate(host, port, queueManager); await transport.ConnectAsync(host, port, context.Channel, context.QueueManager, username, passwordBytes, ct)`
   - Poll loop: iterate `_routingTableService.AllContexts` in while loop; `TryReceiveFromQueueAsync` per inbound queue; apply poison guard (`BackoutCount >= threshold` → dead-letter + Commit + continue); create scope per message; resolve `ICorrelationEngine`, `FlowStateMachineService`; call `ResolveAsync`; route to `StartAsync` (new session) or `AdvanceAsync` (continuing); Commit on success; Backout + log on exception; continue (no crash)
   - Register as `IHostedService` in `Program.cs` or `RegisterApplicationServices.cs`
   - Bind `AsyncFlowWorkerOptions` from `appsettings.json` section `"AsyncFlowWorker"`

### Task 7: Extend Cache Invalidation Listener for Keyspace Events

1. **Update `Rise.Infrastructure/Caching/CacheInvalidationListenerService.cs` `ExecuteAsync`:**
   - After existing config invalidation subscriptions, subscribe to `__keyevent@0__:expired` channel
   - Parse expiry messages: extract key, match against `session-timeout:*` and `step-delay:*:*` patterns
   - On `session-timeout:{instanceId}`: resolve `FlowStateMachineService` from new scope via `IServiceScopeFactory`; call `await fsm.ApplyTimeoutAsync(Guid.Parse(instanceId), ct)`
   - On `step-delay:{instanceId}:{stepCode}`: call `await fsm.ApplyStepDelayExpiredAsync(Guid.Parse(instanceId), stepCode, ct)`
   - Dispatch from synchronous keyspace callback via `Task.Run` (or async subscriber pattern)

2. **Document Redis config requirement:**
   - Local dev README must note: `redis.conf` includes `notify-keyspace-events Ex` (or set via `CONFIG SET notify-keyspace-events Ex` in docker entrypoint)

### Task 8: Docker Setup

1. **Update `docker-compose.yaml`:**
   - Add `ibmmq` service: image `icr.io/ibm-messaging/mq:latest`, port 1414, QM1, MQSC volume mount, environment vars (LICENSE=accept, MQ_QMGR_NAME, MQ_APP_PASSWORD, MQ_ADMIN_PASSWORD)
   - Add `ibmmq` to `engine` service `depends_on`
   - Add MQ environment variables to `engine` service (MQ__Host, MQ__Port, MQ__Channel, MQ__QueueManager, MQ__Username, MQ__Password, AsyncFlowWorker__Enabled, etc.)

2. **Create `config/mq/mqsc/queues.mqsc`:**
   - MQSC commands: `DEFINE QLOCAL('RISE.IN') REPLACE`, `DEFINE QLOCAL('RISE.OUT') REPLACE`, `DEFINE QLOCAL('RISE.IN.DEAD') REPLACE`

3. **Update `.env.example`:**
   - Add `MQ_APP_PASSWORD=passw0rd`, `MQ_ADMIN_PASSWORD=passw0rd`

4. **Update root-level README or create `docs/phase-2-async/local-dev-mq.md`:**
   - Instructions: `docker compose up ibmmq` to start IBM MQ standalone
   - IBM MQ Console access: `https://localhost:9443/ibmmq/console`
   - Default dev queue names and how to add more via MQSC

## Constraints & Validation Rules

### Transport Layer Isolation (§ Summary > Tasks > Task 2, Task 3)

- `IMqTransport` and `ReceivedMessage` live in `Rise.Contracts/Transport/` with **zero** IBM MQ SDK references (§ Summary > Implementation Planner Prompt)
- `IbmMqTransport` and `MqTransportFactory` live in `Rise.Infrastructure/Transport/` — **only** files in solution that may reference IBM MQ SDK types
- `IBMXMSDotnetClient` NuGet is added to `Rise.Infrastructure.csproj` only — **never** to `Rise.Contracts`, `Rise.Engine.Application`, or any other project (§ Summary)

### Connection Pooling Thread-Safety (§ Summary > Tasks > Task 3)

- `IMqTransportFactory.GetOrCreate(host, port, queueManager)` returns thread-safe, connection-cached transport for endpoint tuple (§ Summary > Tasks > Task 3)
- `MqTransportFactory` internal `ConcurrentDictionary<string, IMqTransport>` keyed by `$"{host}:{port}:{queueManager}"` (§ Summary > Tasks > Task 3)
- Concurrent calls with same key via `GetOrAdd` return **same** instance (§ Summary > Tasks > Task 3)
- Does not call `ConnectAsync` — caller (`AsyncFlowWorker`) calls it explicitly during startup (§ Summary > Tasks > Task 3)

### Service Scope Per Message (§ Summary > Tasks > Task 6)

- Each received message processing opens fresh `IServiceScope` via `_serviceScopeFactory.CreateScope()` (§ Summary > Tasks > Task 6)
- Scoped services (`ICorrelationEngine`, `FlowStateMachineService`) resolved from scope — not from root container (§ Summary)
- Scope disposed after FSM call (using pattern: `using var scope = ...`) (§ Summary > Tasks > Task 6)
- **No captive-dependency bugs:** scoped service lifetime is enforced per-message (§ Summary > Tasks > Task 6)

### Poison Message Handling (§ Summary > Tasks > Task 6)

- If `msg.BackoutCount >= AsyncFlowWorkerOptions.PoisonMessageThreshold` (default 5): dead-letter to `{queueName}.DEAD` queue, `await transport.CommitAsync(ct)`, **continue** to next message (§ Summary > Tasks > Task 6)
- Dead-lettered messages are committed, not requeued infinitely (§ Summary > Tasks > Task 6)
- Dead-letter queue name is configurable via `AsyncFlowWorkerOptions.DeadLetterQueueSuffix` (default `".DEAD"`) (§ Summary > Tasks > Task 6)

### Transactional Commit/Backout (§ Summary > Tasks > Task 6)

- On successful FSM processing: `await transport.CommitAsync(ct)` (§ Summary > Tasks > Task 6)
- On any exception during FSM processing: `await transport.BackoutAsync(ct)`, log exception, **continue** to next message (no crash) (§ Summary > Tasks > Task 6)
- Backout rolls back message processing; message remains on queue for retry or poison threshold (§ Summary > Tasks > Task 6)

### Stub Markers & Phase 2 Deferral (§ Summary > Implementation Planner Prompt)

- `RoutingTableServiceStub`, `CorrelationEngineStub`, `FlowStateMachineService` stubs marked with `// STUB — replace with full implementation in [Phase 2 FSM / RoutingTableService] Work Item` (§ Summary > Tasks >
