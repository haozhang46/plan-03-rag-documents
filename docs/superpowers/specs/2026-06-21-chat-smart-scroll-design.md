# Chat Smart Scroll Design

## Objective
新消息或流式内容到达时，若用户已滚动到底部附近，自动滚动到最底部；若用户主动向上滚动查看历史，则不干扰阅读。

## Scope
- Desktop only: `ChatPanel` component (used by `Chat.vue` and `WorkflowRun.vue`)
- Web (`fe/pages/index.vue`) out of scope for now

## UX Behavior

### Smart Stick Logic
- **阈值**: 距底部 32px 以内视为 "near bottom"
- **自动滚动时机**:
  - 用户发送消息时 → 强制滚到底 (`scrollToBottom`)
  - 流式 chunk 到达时 → 仅在 near bottom 时滚动 (`scrollIfNearBottom`)
  - 切换到另一个 thread 时 → 强制滚到底 (`scrollToBottom`)
- **不干扰**: 用户手动滚到顶部看历史时，新消息到达不强制跳转

### No "Jump to Bottom" Button
用户手动滚动后，不显示 "新消息" 或 "滚到底部" 按钮（根据需求选择 B）。

## Technical Design

### Composable: `useSmartScroll.ts`
封装滚动检测与自动滚动逻辑，供 `ChatPanel` 使用。

```ts
export interface UseSmartScrollOptions {
  threshold?: number;      // 距底部多少 px 算 "near bottom"，默认 32
}

export interface UseSmartScrollReturn {
  containerRef: Ref<HTMLElement | null>;
  scrollToBottom: (behavior?: ScrollBehavior) => void;
  isNearBottom: Ref<boolean>;
  scrollIfNearBottom: () => void;  // 核心：若 near bottom 则滚动
}

export function useSmartScroll(options?: UseSmartScrollOptions): UseSmartScrollReturn
```

**实现要点**:
- 监听容器 `scroll` 事件更新 `isNearBottom`
- `scrollToBottom`: 设置 `container.scrollTop = container.scrollHeight - container.clientHeight`
- `scrollIfNearBottom`: 若 `isNearBottom.value` 为 true 则调用 `scrollToBottom`
- Throttle: 滚动检测 throttle 16ms，防止高频触发

### ChatPanel.vue 集成
- 用 `useSmartScroll()` 获取 `containerRef` 绑定到消息列表容器
- `watch(() => props.messages.length, scrollIfNearBottom)`
- `watch(() => props.activeThreadId, scrollToBottom)`
- `watch(() => props.streaming, (v) => v && scrollIfNearBottom())`

### 错误处理
- 容器 ref 为 null 时静默跳过，不抛错

### Testing
- Vitest 单测 `useSmartScroll.test.ts`:
  1. 模拟 scrollTop/scrollHeight/clientHeight，验证 `isNearBottom` 计算
  2. 验证 `scrollToBottom` 正确设置 scrollTop
  3. 验证 `scrollIfNearBottom` 仅在 near bottom 时滚动
  4. 验证 throttle 在 16ms 内只触发一次

## Files Changed
1. `desktop/src/composables/useSmartScroll.ts` (new)
2. `desktop/src/components/chat/ChatPanel.vue` (modify)
3. `desktop/tests/composables/useSmartScroll.test.ts` (new)

## Out of Scope
- Web 端 (`fe/pages/index.vue`) 的 smart scroll
- "Jump to bottom" floating button UI
- 跨 thread 的滚动位置记忆 (restore scroll position when returning to thread)
