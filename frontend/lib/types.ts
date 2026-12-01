// 后端 Pydantic 模型的镜像。字段名改后端时，这里必须同步改。

export type User = {
    id: number;
    email: string;
    display_name: string | null;
    // 跨会话记忆总开关；老后端可能没有这个字段，读取时用 ?? false 兜底
    memory_enabled: boolean;
    // 思考模式；强度只在开启时生效
    thinking_enabled: boolean;
    reasoning_effort: "low" | "high" | "max";
};

// 预设的生效方式：assistant = 叠加在能力块之上；roleplay = 只用预设。
export type PromptMode = "assistant" | "roleplay";

export type Thread = {
    id: string;
    title: string;
    active_workflow: string | null;
    preset_id: number | null;
    prompt_mode: PromptMode;
    created_at: string;
    updated_at: string;
};

// 用户导入的酒馆预设；content 是后端解析后的系统提示词。
export type PromptPreset = {
    id: number;
    name: string;
    content: string;
    created_at: string;
};

// 导入接口多返回一个 skipped：告诉用户哪些条目被丢了、为什么。
export type PresetImportResult = PromptPreset & {
    skipped: string[];
};

// 预设里的一个候选条目
export type PresetBlock = {
    identifier: string;
    name: string;
    chars: number;
    // 实际是否生效（套过用户覆盖之后）
    enabled: boolean;
    // 预设里的默认状态；false 表示作者默认关着，用户可以手动打开
    default_enabled: boolean;
};

// 详情：候选清单 + 用户覆盖表 + 当前生效字数
export type PresetDetail = PromptPreset & {
    chars: number;
    blocks: PresetBlock[];
    overrides: Record<string, boolean>;
};

export type MessageRole = "user" | "assistant" | "tool" | "system";

// 检索引用；字段来自 retrieve_sources() 的返回。
export type Source = {
    source_id: string;
    doc_id: string;
    clause_name: string;
    section_path: string;
    content: string;
};

// 一条消息：后端历史（数字 id）和本地乐观插入（tmp- 开头）共用这个形状。
export type ChatMessage = {
    id: string;
    role: MessageRole;
    content: string;
    created_at: string;
    sources?: Source[] | null;
    run_id?: string | null;
    // 还在接收 delta。
    streaming?: boolean;
    // 停在审批中断点，等用户点按钮。
    waiting?: boolean;
    // 本轮开始时间戳，用来显示「已思考 2.4s」。
    startedAt?: number;
    // 模型的思考内容；只在开启思考模式时有值
    reasoning?: string | null;
    // 按预设正则清洗后的显示文本；为空表示没清洗过
    displayContent?: string | null;
    // 这条消息附带的文件；只有 user 消息会有值
    attachmentFileId?: string | null;
    attachmentKind?: "image" | "document" | null;
    attachmentName?: string | null;
};

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";

export type ApprovalCardData = {
    approval_id: string;
    tool_name: string;
    args: Record<string, unknown>;
    risk_note: string | null;
    expires_at: string | null;
};

export type ApprovalRecord = {
    id: string;
    thread_id: string;
    tool_name: string;
    args_json: Record<string, unknown>;
    edited_args: Record<string, unknown> | null;
    risk_note: string | null;
    status: ApprovalStatus;
    decided_at: string | null;
    decision_note: string | null;
    expires_at: string | null;
    created_at: string;
};

export type DonePayload = {
    ok: boolean;
    run_id?: string;
    message_id?: number;
    sources?: number;
    interrupted?: boolean;
    cards?: number;
    display_content?: string | null;
};

export type StreamEvent =
    | { event: "message"; data: { delta: string } }
    | { event: "reasoning"; data: { delta: string } }
    | { event: "additional_info"; data: { sources: Source[] } }
    | { event: "interrupt"; data: ApprovalCardData }
    | { event: "error"; data: { message: string } }
    | { event: "done"; data: DonePayload };

export type TraceStep = {
    step: number;
    kind: string;
    name: string | null;
    input: Record<string, unknown> | null;
    output: Record<string, unknown> | null;
    latency_ms: number | null;
    prompt_tokens: number | null;
    completion_tokens: number | null;
    created_at: string;
};

export type Trace = {
    run_id: string;
    thread_id: string;
    steps: TraceStep[];
};

export type DocumentRow = {
    id: string;
    filename: string;
    mime_type: string;
    size_bytes: number;
    status: string;
    version: number;
    page_count: number | null;
    char_count: number | null;
    is_indexed: boolean;
    parser: string | null;
    error_message: string | null;
    created_at: string;
};

export type SearchHit = {
    child_id: string;
    doc_id: string;
    parent_id: string;
    section_path: string;
    raw_content: string;
    score: number;
};

export type SearchResult = {
    query: string;
    hits: SearchHit[];
};

export type UploadedFile = {
    file_id: string;
    filename: string;
    suffix: string;
    size: number;
    char_count: number;
    token_estimate: number;
    // 后端返回；老后端没有这个字段时按文档处理
    kind?: "document" | "image";
    // 仅前端使用：本地 object URL，用来显示缩略图
    previewUrl?: string;
};
