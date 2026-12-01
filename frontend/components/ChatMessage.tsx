"use client";

import { useEffect, useMemo, useState } from "react";
import { Brain, Check, ChevronDown, Copy, FileText, GitBranch, Loader2, UserRound } from "lucide-react";
import BrandMark from "./BrandMark";
import Markdown from "./Markdown";
import type { ChatMessage as ChatMessageType } from "@/lib/types";
import { formatClock, formatElapsed } from "@/lib/format";
import { fetchFileBlob, normalizeSources } from "@/lib/api";
import { splitPresetOutput, type OutputBlock } from "@/lib/presetOutput";
import { cn } from "@/lib/cn";

type Props = {
    message: ChatMessageType;
    activeSourceId?: string | null;
    onCite?: (sourceId: string) => void;
    onOpenSources?: (message: ChatMessageType) => void;
    onOpenTrace?: (runId: string) => void;
};

// 计时器：只在「思考中」这一段挂载，避免整页每秒重渲染。
function ThinkingRow({ startedAt }: { startedAt: number }) {
    const [elapsed, setElapsed] = useState(() => formatElapsed(startedAt));

    useEffect(() => {
        const timer = window.setInterval(() => setElapsed(formatElapsed(startedAt)), 200);
        return () => window.clearInterval(timer);
    }, [startedAt]);

    return (
        <div className="flex items-center gap-2.5 py-0.5 text-sm text-muted-foreground">
            <span className="flex items-end gap-1">
                <span className="thinking-dot size-1.5 rounded-full bg-current" />
                <span className="thinking-dot size-1.5 rounded-full bg-current" />
                <span className="thinking-dot size-1.5 rounded-full bg-current" />
            </span>
            <span className="sheen">正在检索与思考</span>
            <span className="font-mono text-[11px] tabular-nums text-muted-foreground/70">{elapsed}</span>
        </div>
    );
}

// 消息里的图片：先用 file_id 取 blob，再转成本地 URL 给 <img> 用。
function useAttachmentUrl(fileId?: string | null) {
    // 带上 fileId 一起存：换消息时不会短暂显示上一张图
    const [loaded, setLoaded] = useState<{ id: string; url: string } | null>(null);

    useEffect(() => {
        if (!fileId) return;
        let cancelled = false;
        let objectUrl: string | null = null;

        fetchFileBlob(fileId)
            .then((blob) => {
                if (cancelled) return;
                objectUrl = URL.createObjectURL(blob);
                setLoaded({ id: fileId, url: objectUrl });
            })
            .catch(() => {
                // 取不到就只显示文字，不打断阅读
            });

        return () => {
            cancelled = true;
            if (objectUrl) URL.revokeObjectURL(objectUrl);
        };
    }, [fileId]);

    return loaded && loaded.id === fileId ? loaded.url : null;
}

// 模型的思考内容：流式时自动展开，正文开始输出后自动收起。
function ReasoningBlock({ reasoning, streaming }: { reasoning: string; streaming: boolean }) {
    const [override, setOverride] = useState<boolean | null>(null);
    const open = override ?? streaming;

    return (
        <div className="mb-2 rounded-lg border border-dashed bg-muted/30 px-2 py-1.5">
            <button
                type="button"
                onClick={() => setOverride(!open)}
                className="flex w-full items-center gap-1.5 text-[10px] text-muted-foreground transition-colors hover:text-foreground"
            >
                {streaming ? <Loader2 className="size-3 animate-spin" /> : <Brain className="size-3" />}
                <span>{streaming ? "思考中…" : `思考过程 · ${reasoning.length} 字`}</span>
                <ChevronDown className={cn("ml-auto size-3 transition-transform", open && "rotate-180")} />
            </button>
            {open && (
                <pre className="scroll-slim mt-1.5 max-h-52 overflow-y-auto whitespace-pre-wrap break-words text-[11px] leading-relaxed text-muted-foreground">
                    {reasoning}
                </pre>
            )}
        </div>
    );
}

// 预设写作类模型会把「规划/审稿」也写进正文。这里把它们收进折叠区，
// 正文只留 <main> 的内容；想核对原文随时能展开。
function InternalOutput({ blocks, raw }: { blocks: OutputBlock[]; raw: string }) {
    const [open, setOpen] = useState(false);
    const [showRaw, setShowRaw] = useState(false);

    return (
        <div className="mt-3 border-t border-dashed pt-2">
            <div className="flex items-center gap-2">
                <button
                    type="button"
                    onClick={() => setOpen((value) => !value)}
                    className="inline-flex items-center gap-1 rounded-full border bg-muted/40 px-2 py-0.5 text-[10px] text-muted-foreground transition-colors hover:text-foreground"
                >
                    <ChevronDown className={cn("size-3 transition-transform", open && "rotate-180")} />
                    内部过程 · {blocks.length} 段
                </button>
                <button
                    type="button"
                    onClick={() => {
                        setOpen(true);
                        setShowRaw((value) => !value);
                    }}
                    className="text-[10px] text-muted-foreground underline underline-offset-2 transition-colors hover:text-foreground"
                >
                    {showRaw ? "看拆分" : "看原文"}
                </button>
            </div>

            {open &&
                (showRaw ? (
                    <pre className="scroll-slim mt-2 max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-muted/30 p-2 text-[11px] leading-relaxed text-muted-foreground">
                        {raw}
                    </pre>
                ) : (
                    <div className="mt-2 space-y-2">
                        {blocks.map((block, index) => (
                            <div key={`${block.tag}-${index}`} className="rounded-lg bg-muted/30 p-2">
                                <p className="mb-1 text-[10px] font-medium text-muted-foreground">{block.label}</p>
                                <pre className="scroll-slim max-h-48 overflow-y-auto whitespace-pre-wrap break-words text-[11px] leading-relaxed text-muted-foreground">
                                    {block.text}
                                </pre>
                            </div>
                        ))}
                    </div>
                ))}
        </div>
    );
}

export default function ChatMessage({ message, activeSourceId, onCite, onOpenSources, onOpenTrace }: Props) {
    const [copied, setCopied] = useState(false);
    // 清洗后的文本是默认显示；这里允许临时切回原文
    const [showRaw, setShowRaw] = useState(false);
    // 只有图片才去拉二进制；文档不请求，避免白下载一遍 PDF
    const isImage = message.attachmentKind === "image";
    const attachmentUrl = useAttachmentUrl(isImage ? message.attachmentFileId : null);
    const sources = normalizeSources(message.sources);
    // 有清洗结果就用清洗结果，否则用原文
    const source = showRaw ? message.content : (message.displayContent ?? message.content);
    // 助手消息里可能带 <delivery>/<main>/<review_cot>/<tail>，正文只取 main
    const output = useMemo(
        () =>
            message.role === "assistant"
                ? splitPresetOutput(source, message.streaming)
                : { body: source, extras: [] as OutputBlock[], cleaned: false },
        [message.role, source, message.streaming]
    );
    const isUser = message.role === "user";
    const isSystem = message.role === "system";

    async function copy() {
        try {
            // 复制正文而不是原文：用户要的是故事，不是 <delivery> 标签
            await navigator.clipboard.writeText(output.body);
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1600);
        } catch {
            // 没权限就算了
        }
    }

    if (isSystem) {
        return (
            <div className="fade-up flex justify-center py-1">
                <span className="inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-[11px] text-muted-foreground shadow-sm">
                    <span className="size-1.5 rounded-full bg-waiting" />
                    {message.content}
                </span>
            </div>
        );
    }

    if (isUser) {
        return (
            <div className="fade-up flex justify-end gap-3">
                <div className="flex max-w-[min(680px,86%)] flex-col items-end gap-1">
                    <div className="rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm leading-relaxed text-primary-foreground shadow-sm">
                        {isImage && attachmentUrl && (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img
                                src={attachmentUrl}
                                alt="附件图片"
                                className="mb-2 max-h-72 max-w-full rounded-lg border border-primary-foreground/20 object-contain"
                            />
                        )}
                        {!isImage && message.attachmentFileId && (
                            <div className="mb-2 flex max-w-full items-center gap-1.5 rounded-lg border border-primary-foreground/20 bg-primary-foreground/10 px-2 py-1.5 text-[11px]">
                                <FileText className="size-3.5 shrink-0" />
                                <span className="truncate">{message.attachmentName ?? "文档附件"}</span>
                            </div>
                        )}
                        <p className="whitespace-pre-wrap break-words">{message.content}</p>
                    </div>
                    <span className="pr-1 text-[10px] text-muted-foreground/70">{formatClock(message.created_at)}</span>
                </div>
                <div className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full border bg-card text-muted-foreground">
                    <UserRound className="size-3.5" />
                </div>
            </div>
        );
    }

    return (
        <div className="fade-up group flex gap-3">
            <BrandMark className="mt-0.5 size-7" />

            <div className="min-w-0 flex-1">
                <div className="mb-1 flex items-center gap-2 text-[11px] text-muted-foreground">
                    <span className="font-medium text-foreground/80">Steward</span>
                    <span>{formatClock(message.created_at)}</span>
                    {message.displayContent && message.displayContent !== message.content && (
                        <button
                            type="button"
                            onClick={() => setShowRaw((value) => !value)}
                            className="rounded-full border px-1.5 py-0.5 text-[10px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                            title="预设正则会改写显示文本；这里可以切回模型原文"
                        >
                            {showRaw ? "看清洗版" : "已按预设清洗 · 看原文"}
                        </button>
                    )}
                    {message.streaming && (
                        <span className="inline-flex items-center gap-1 text-running">
                            <Loader2 className="size-3 animate-spin" />
                            生成中
                        </span>
                    )}
                    {message.waiting && (
                        <span className="inline-flex items-center gap-1 text-waiting-foreground">
                            <span className="size-1.5 rounded-full bg-waiting" />
                            等待确认
                        </span>
                    )}
                </div>

                <div className="rounded-2xl rounded-tl-md border bg-card px-4 py-3 text-card-foreground shadow-[0_1px_2px_rgb(0_0_0/0.03)]">
                    {message.streaming && !message.content && message.startedAt !== undefined ? (
                        <ThinkingRow startedAt={message.startedAt} />
                    ) : (
                        <div className={cn(message.streaming && "stream-caret")}>
                            {message.reasoning ? (
                                <ReasoningBlock
                                    reasoning={message.reasoning}
                                    streaming={Boolean(message.streaming && !message.content)}
                                />
                            ) : null}
                            <Markdown
                                content={output.body}
                                sources={sources}
                                activeSourceId={activeSourceId}
                                onCite={onCite}
                            />
                        </div>
                    )}

                    {output.extras.length > 0 && <InternalOutput blocks={output.extras} raw={message.content} />}

                    {message.waiting && !message.content && (
                        <p className="mt-2 text-xs text-muted-foreground">
                            工具调用需要你确认后才会继续，按钮在下方。
                        </p>
                    )}
                </div>

                <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
                    {sources.length > 0 && (
                        <button
                            type="button"
                            onClick={() => onOpenSources?.(message)}
                            className="inline-flex items-center gap-1 rounded-full border bg-card px-2 py-0.5 transition-colors hover:bg-accent hover:text-foreground"
                        >
                            <FileText className="size-3" />
                            引用 {sources.length}
                        </button>
                    )}

                    <button
                        type="button"
                        onClick={copy}
                        className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 opacity-100 transition-colors hover:bg-accent hover:text-foreground sm:opacity-0 sm:group-hover:opacity-100"
                    >
                        {copied ? <Check className="size-3" /> : <Copy className="size-3" />}
                        {copied ? "已复制" : "复制"}
                    </button>

                    {message.run_id && (
                        <button
                            type="button"
                            onClick={() => onOpenTrace?.(message.run_id as string)}
                            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 opacity-100 transition-colors hover:bg-accent hover:text-foreground sm:opacity-0 sm:group-hover:opacity-100"
                        >
                            <GitBranch className="size-3" />
                            轨迹
                        </button>
                    )}

                    {sources.length > 0 && (
                        <span className="hidden items-center gap-1 sm:inline-flex">
                            {sources.slice(0, 2).map((source, index) => (
                                <button
                                    key={source.source_id}
                                    type="button"
                                    onClick={() => onCite?.(source.source_id)}
                                    className="max-w-[180px] truncate rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                                    title={`${source.clause_name} · ${source.section_path}`}
                                >
                                    [{index + 1}] {source.clause_name}
                                </button>
                            ))}
                        </span>
                    )}
                </div>
            </div>
        </div>
    );
}
