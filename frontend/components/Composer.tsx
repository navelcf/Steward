"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Brain, FileText, Loader2, Paperclip, Square, X } from "lucide-react";
import type { UploadedFile } from "@/lib/types";
import { formatBytes, formatNumber } from "@/lib/format";
import { cn } from "@/lib/cn";

type Props = {
    value: string;
    onChange: (value: string) => void;
    onSend: () => void;
    streaming?: boolean;
    disabled?: boolean;
    attachment: UploadedFile | null;
    attaching?: boolean;
    onAttach: (file: File) => void;
    onRemoveAttachment: () => void;
    onStop: () => void;
    placeholder?: string;
    // 思考模式放在输入框右下角，跟发送按钮并排
    thinkingEnabled: boolean;
    reasoningEffort: "low" | "high" | "max";
    onToggleThinking: (enabled: boolean) => void;
    onChangeEffort: (effort: "low" | "high" | "max") => void;
};

const ACCEPT = ".pdf,.docx,.md,.txt,image/png,image/jpeg,image/webp,image/gif";

const EFFORT_LABEL: Record<"low" | "high" | "max", string> = { low: "低", high: "高", max: "最高" };

// 输入框右下角的小胶囊：显示当前思考档位，点开调开关和强度
function ThinkingChip({
    enabled,
    effort,
    onToggle,
    onChangeEffort,
}: {
    enabled: boolean;
    effort: "low" | "high" | "max";
    onToggle: (enabled: boolean) => void;
    onChangeEffort: (effort: "low" | "high" | "max") => void;
}) {
    const [open, setOpen] = useState(false);
    const ref = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (!open) return;
        function onDocClick(event: MouseEvent) {
            if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
        }
        document.addEventListener("mousedown", onDocClick);
        return () => document.removeEventListener("mousedown", onDocClick);
    }, [open]);

    return (
        <div ref={ref} className="relative mb-0.5 shrink-0">
            <button
                type="button"
                onClick={() => setOpen((value) => !value)}
                title="思考模式与强度"
                className={cn(
                    "flex h-8 items-center gap-1 rounded-full border px-2 text-[11px] font-medium transition-colors",
                    enabled
                        ? "border-primary/40 bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-accent hover:text-foreground"
                )}
            >
                <Brain className="size-3.5" />
                {/* 手机上只留图标，避免挤占输入框 */}
                <span className="hidden sm:inline">{enabled ? `思考·${EFFORT_LABEL[effort]}` : "思考·关"}</span>
            </button>

            {open && (
                <div className="absolute bottom-full right-0 z-30 mb-2 w-56 rounded-xl border bg-card p-2.5 shadow-lg">
                    <div className="flex items-center gap-2">
                        <span className="flex-1 text-[11px] font-medium">思考模式</span>
                        <button
                            type="button"
                            onClick={() => onToggle(!enabled)}
                            className={cn(
                                "flex h-4 w-7 items-center rounded-full p-0.5 transition-colors",
                                enabled ? "bg-primary" : "bg-muted-foreground/25"
                            )}
                        >
                            <span
                                className={cn(
                                    "size-3 rounded-full bg-background shadow-sm transition-transform",
                                    enabled && "translate-x-3"
                                )}
                            />
                        </button>
                    </div>

                    <div
                        className={cn(
                            "mt-2 grid grid-cols-3 gap-0.5 rounded-lg bg-muted p-0.5",
                            !enabled && "pointer-events-none opacity-40"
                        )}
                    >
                        {(["low", "high", "max"] as const).map((value) => (
                            <button
                                key={value}
                                type="button"
                                onClick={() => onChangeEffort(value)}
                                className={cn(
                                    "rounded-md py-1 text-[10px] font-medium transition-colors",
                                    effort === value
                                        ? "bg-card text-foreground shadow-sm"
                                        : "text-muted-foreground hover:text-foreground"
                                )}
                            >
                                {EFFORT_LABEL[value]}
                            </button>
                        ))}
                    </div>

                    <p className="mt-2 text-[10px] leading-relaxed text-muted-foreground">
                        开启后先推理再回答，更慢更贵；思考过程会折叠显示在回答上方。
                    </p>
                </div>
            )}
        </div>
    );
}

export default function Composer({
    value,
    onChange,
    onSend,
    streaming,
    disabled,
    attachment,
    attaching,
    onAttach,
    onRemoveAttachment,
    onStop,
    placeholder,
    thinkingEnabled,
    reasoningEffort,
    onToggleThinking,
    onChangeEffort,
}: Props) {
    const textareaRef = useRef<HTMLTextAreaElement>(null);
    const inputRef = useRef<HTMLInputElement>(null);
    const [dragging, setDragging] = useState(false);

    const canSend = !disabled && !streaming && !attaching && value.trim().length > 0;

    function submit() {
        if (!canSend) return;
        onSend();
        if (textareaRef.current) textareaRef.current.style.height = "auto";
    }

    function pick(file: File | undefined) {
        if (!file) return;
        onAttach(file);
    }

    return (
        <div className="border-t bg-background/80 px-3 py-3 backdrop-blur-md sm:px-5">
            <div
                onDragOver={(event) => {
                    event.preventDefault();
                    setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                    event.preventDefault();
                    setDragging(false);
                    pick(event.dataTransfer.files?.[0]);
                }}
                className={cn(
                    "mx-auto flex max-w-3xl flex-col gap-2 rounded-2xl border bg-card p-2 shadow-sm transition-shadow focus-within:shadow-md",
                    dragging && "border-primary/50 ring-2 ring-primary/10"
                )}
            >
                {attachment && (
                    <div className="mx-1 mt-0.5 flex items-center gap-2 rounded-lg border bg-muted/60 px-2.5 py-1.5 text-xs">
                        {attachment.previewUrl ? (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img
                                src={attachment.previewUrl}
                                alt={attachment.filename}
                                className="size-9 shrink-0 rounded object-cover"
                            />
                        ) : (
                            <FileText className="size-3.5 shrink-0 text-muted-foreground" />
                        )}
                        <span className="min-w-0 flex-1 truncate font-medium">{attachment.filename}</span>
                        <span className="shrink-0 text-[10px] text-muted-foreground">
                            {attachment.previewUrl
                                ? `图片 · ${formatBytes(attachment.size)}`
                                : `${formatBytes(attachment.size)} · 约 ${formatNumber(attachment.token_estimate)} tokens`}
                        </span>
                        <button
                            type="button"
                            onClick={onRemoveAttachment}
                            title="移除附件"
                            className="shrink-0 rounded p-0.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                        >
                            <X className="size-3.5" />
                        </button>
                    </div>
                )}

                <div className="flex items-end gap-1.5">
                    <input
                        ref={inputRef}
                        type="file"
                        accept={ACCEPT}
                        className="hidden"
                        onChange={(event) => {
                            pick(event.target.files?.[0]);
                            event.target.value = "";
                        }}
                    />
                    <button
                        type="button"
                        onClick={() => inputRef.current?.click()}
                        disabled={streaming || attaching}
                        title="附加文档（PDF / DOCX / MD / TXT，≤ 20MB）"
                        className="mb-0.5 flex size-8 shrink-0 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-40"
                    >
                        {attaching ? <Loader2 className="size-4 animate-spin" /> : <Paperclip className="size-4" />}
                    </button>

                    <textarea
                        ref={textareaRef}
                        rows={1}
                        value={value}
                        disabled={disabled}
                        onChange={(event) => {
                            onChange(event.target.value);
                            const el = event.currentTarget;
                            el.style.height = "auto";
                            el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
                        }}
                        onKeyDown={(event) => {
                            // 中文输入法还在选词时按 Enter 是确认候选，不能发送。
                            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                                event.preventDefault();
                                submit();
                            }
                        }}
                        placeholder={placeholder ?? "问点什么，或把文档里的问题丢进来…"}
                        className="max-h-[160px] flex-1 resize-none bg-transparent px-1.5 py-1.5 text-sm leading-relaxed outline-none placeholder:text-muted-foreground/70 disabled:opacity-60"
                    />

                    <ThinkingChip
                        enabled={thinkingEnabled}
                        effort={reasoningEffort}
                        onToggle={onToggleThinking}
                        onChangeEffort={onChangeEffort}
                    />

                    {streaming ? (
                        <button
                            type="button"
                            onClick={onStop}
                            title="停止生成"
                            className="mb-0.5 flex size-8 shrink-0 items-center justify-center rounded-full border text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                        >
                            <Square className="size-3 fill-current" />
                        </button>
                    ) : (
                        <button
                            type="button"
                            onClick={submit}
                            disabled={!canSend}
                            title="发送（Enter）"
                            className="mb-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground transition-transform active:scale-95 disabled:opacity-30"
                        >
                            <ArrowUp className="size-4" />
                        </button>
                    )}
                </div>
            </div>

            <p className="mx-auto mt-1.5 flex max-w-3xl items-center gap-2 px-1 text-[10px] text-muted-foreground">
                <span>Enter 发送 · Shift + Enter 换行</span>
                <span className="text-muted-foreground/40">·</span>
                <span>附件会随本轮问题一起读入</span>
            </p>
        </div>
    );
}
