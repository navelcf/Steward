"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ChevronDown, FileJson, Loader2, SlidersHorizontal, Trash2, Upload, X } from "lucide-react";
import { deletePreset, getPreset, importPreset, listPresets, setPresetToggles, setThreadPrompt } from "@/lib/api";
import type { PresetBlock, PresetDetail, PresetImportResult, PromptMode, PromptPreset, Thread } from "@/lib/types";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/cn";

type Props = {
    open: boolean;
    onClose: () => void;
    // 当前会话；为空时只能管理预设，不能绑定
    threadId: string | null;
    activePresetId: number | null;
    activeMode: PromptMode;
    // 绑定/解绑成功后把新的 thread 交给父组件，避免再拉一次列表
    onBound: (thread: Thread) => void;
};

export default function PresetDialog({
    open,
    onClose,
    threadId,
    activePresetId,
    activeMode,
    onBound,
}: Props) {
    const [presets, setPresets] = useState<PromptPreset[]>([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [name, setName] = useState("");
    const [raw, setRaw] = useState("");
    const [importing, setImporting] = useState(false);
    const [feedback, setFeedback] = useState<PresetImportResult | null>(null);
    const [binding, setBinding] = useState<number | null>(null);
    const [deleting, setDeleting] = useState<number | null>(null);
    // 乐观模式：点下去立刻变色，请求失败再退回原值。
    // 不做这个的话，要等一个来回才响应，用户会以为没点上而再点一次。
    const [pendingMode, setPendingMode] = useState<PromptMode | null>(null);
    // 展开的预设与它的候选条目；同一时间只展开一个
    const [detailId, setDetailId] = useState<number | null>(null);
    const [detail, setDetail] = useState<PresetDetail | null>(null);
    const [detailLoading, setDetailLoading] = useState(false);
    const [toggling, setToggling] = useState<string | null>(null);
    const mode = pendingMode ?? activeMode;
    const fileRef = useRef<HTMLInputElement>(null);

    // 事件处理里调用：失败只影响列表，不打断当前操作
    const refresh = useCallback(async () => {
        try {
            setPresets(await listPresets());
        } catch (err) {
            setError(err instanceof Error ? err.message : "预设加载失败");
        }
    }, []);

    // 每次打开都重新拉一次：可能在其他标签页改过。
    // 这里用 promise 链而不是 async 函数，避免在 effect 里同步 setState（React 19 规则）。
    useEffect(() => {
        if (!open) return;
        let cancelled = false;
        listPresets()
            .then((rows) => {
                if (cancelled) return;
                setPresets(rows);
                setLoading(false);
            })
            .catch((err: unknown) => {
                if (cancelled) return;
                setError(err instanceof Error ? err.message : "预设加载失败");
                setLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [open]);

    // Esc 关闭
    useEffect(() => {
        if (!open) return;
        const onKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") onClose();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [open, onClose]);

    async function handleFile(event: React.ChangeEvent<HTMLInputElement>) {
        const file = event.target.files?.[0];
        if (!file) return;
        setError("");
        try {
            const text = await file.text();
            setRaw(text);
            // 文件名去掉 .json 当默认预设名，用户可以改
            if (!name.trim()) setName(file.name.replace(/\.json$/i, ""));
        } catch {
            setError("读取文件失败，可以直接把 JSON 粘贴到下面的输入框");
        } finally {
            // 允许重复选同一个文件
            event.target.value = "";
        }
    }

    async function handleImport() {
        setError("");
        setFeedback(null);
        if (!name.trim()) {
            setError("给预设起个名字");
            return;
        }
        if (!raw.trim()) {
            setError("先粘贴或选择一份预设 JSON");
            return;
        }

        setImporting(true);
        try {
            const result = await importPreset(name.trim(), raw);
            setFeedback(result);
            setName("");
            setRaw("");
            setDetailId(null);
            setDetail(null);
            await refresh();
            // 已经在某个会话里就顺手绑上，省一次点击
            if (threadId) {
                const thread = await setThreadPrompt(threadId, result.id, mode);
                onBound(thread);
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : "导入失败");
        } finally {
            setImporting(false);
        }
    }

    async function handleBind(presetId: number | null) {
        if (!threadId) return;
        setError("");
        setBinding(presetId ?? -1);
        try {
            const thread = await setThreadPrompt(threadId, presetId, mode);
            onBound(thread);
        } catch (err) {
            setError(err instanceof Error ? err.message : "绑定失败");
        } finally {
            setBinding(null);
        }
    }

    // 切模式不改预设：只把同一个 preset_id 和新的 mode 一起提交
    async function handleMode(next: PromptMode) {
        if (!threadId || next === mode || binding !== null) return;
        setError("");
        setPendingMode(next);
        setBinding(-1);
        try {
            const thread = await setThreadPrompt(threadId, activePresetId, next);
            onBound(thread);
        } catch (err) {
            setError(err instanceof Error ? err.message : "切换模式失败");
        } finally {
            // 无论成败都清掉乐观值：成功时父组件的 activeMode 已经更新，失败时退回原值
            setPendingMode(null);
            setBinding(null);
        }
    }

    async function handleDelete(presetId: number) {
        setError("");
        setDeleting(presetId);
        try {
            if (detailId === presetId) {
                setDetailId(null);
                setDetail(null);
            }
            await deletePreset(presetId);
            // 删的正好是当前会话用的：顺手解绑，避免 header 还显示一个不存在的名字
            if (activePresetId === presetId && threadId) {
                const thread = await setThreadPrompt(threadId, null, mode);
                onBound(thread);
            }
            await refresh();
        } catch (err) {
            setError(err instanceof Error ? err.message : "删除失败");
        } finally {
            setDeleting(null);
        }
    }

    // 展开/收起条目清单；展开时现拉详情，避免列表接口背太重的数据
    async function toggleExpand(preset: PromptPreset) {
        if (detailId === preset.id) {
            setDetailId(null);
            setDetail(null);
            return;
        }
        setDetailId(preset.id);
        setDetail(null);
        setDetailLoading(true);
        setError("");
        try {
            setDetail(await getPreset(preset.id));
        } catch (err) {
            setError(err instanceof Error ? err.message : "条目加载失败");
            setDetailId(null);
        } finally {
            setDetailLoading(false);
        }
    }

    // 开/关一条：把完整的覆盖表提交，后端重算 content 后回传
    // 覆盖表只记"和预设默认值不同"的条目，所以这里直接翻转当前值
    async function handleToggleBlock(block: PresetBlock) {
        if (!detail || toggling !== null) return;
        const nextOverrides = { ...detail.overrides, [block.identifier]: !block.enabled };

        setToggling(block.identifier);
        setError("");
        try {
            const updated = await setPresetToggles(detail.id, nextOverrides);
            setDetail(updated);
            // 列表里那行显示的字数也要跟着变
            setPresets((prev) =>
                prev.map((item) => (item.id === updated.id ? { ...item, content: updated.content } : item))
            );
        } catch (err) {
            setError(err instanceof Error ? err.message : "切换失败");
        } finally {
            setToggling(null);
        }
    }

    if (!open) return null;

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6">
            <button
                type="button"
                aria-label="关闭"
                onClick={onClose}
                className="absolute inset-0 bg-foreground/25 backdrop-blur-[2px]"
            />

            <div
                role="dialog"
                aria-modal="true"
                aria-label="提示词预设"
                className="fade-up relative flex max-h-[86vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border bg-card shadow-xl"
            >
                <header className="flex items-center gap-2 border-b px-4 py-3">
                    <SlidersHorizontal className="size-4 shrink-0 text-muted-foreground" />
                    <h2 className="shrink-0 whitespace-nowrap text-sm font-medium tracking-tight">提示词预设</h2>
                    <span className="hidden text-[10px] text-muted-foreground sm:inline">
                        {mode === "roleplay"
                            ? "替换系统提示词，并关闭检索、记忆与写文件"
                            : "叠加在 Steward 规则之上，只影响语气与人设"}
                    </span>
                    <button
                        type="button"
                        onClick={onClose}
                        className="ml-auto rounded-lg p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                        aria-label="关闭"
                    >
                        <X className="size-4" />
                    </button>
                </header>

                <div className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-4">
                    {/* 当前绑定 */}
                    <div className="mb-4 rounded-xl border bg-muted/30 px-3 py-2.5">
                        <p className="text-[11px] text-muted-foreground">
                            {threadId
                                ? activePresetId
                                    ? "当前会话：已启用自定义预设"
                                    : "当前会话：使用默认系统提示词"
                                : "还没有会话。先发一条消息，再回来绑定预设。"}
                        </p>
                        {activePresetId !== null && threadId && (
                            <button
                                type="button"
                                onClick={() => handleBind(null)}
                                disabled={binding !== null}
                                className="mt-1.5 text-[11px] font-medium text-muted-foreground underline underline-offset-2 transition-colors hover:text-foreground disabled:opacity-60"
                            >
                                取消绑定，回到默认
                            </button>
                        )}
                    </div>

                    {/* 模式切换：决定 system 是「叠加」还是「替换」 */}
                    <div className="mb-4">
                        <div className="grid grid-cols-2 gap-1 rounded-xl bg-muted p-1">
                            <button
                                type="button"
                                onClick={() => handleMode("assistant")}
                                disabled={!threadId || binding !== null}
                                className={cn(
                                    "rounded-lg px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50",
                                    mode === "assistant"
                                        ? "bg-card text-foreground shadow-sm"
                                        : "text-muted-foreground"
                                )}
                            >
                                助手模式
                            </button>
                            <button
                                type="button"
                                onClick={() => handleMode("roleplay")}
                                disabled={!threadId || binding !== null}
                                className={cn(
                                    "rounded-lg px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50",
                                    mode === "roleplay"
                                        ? "bg-card text-foreground shadow-sm"
                                        : "text-muted-foreground"
                                )}
                            >
                                角色模式
                            </button>
                        </div>
                        <p className="mt-1.5 px-1 text-[10px] leading-relaxed text-muted-foreground">
                            {mode === "roleplay"
                                ? "只用预设：不检索文档、不召回记忆、不能保存笔记，工具只剩查时间。"
                                : "能力块 + 预设：检索、引用、审批全部保留，预设只影响语气与人设。"}
                        </p>
                        {mode === "roleplay" && activePresetId === null && threadId && (
                            <p className="mt-1 px-1 text-[10px] leading-relaxed text-waiting-foreground">
                                角色模式还没选预设，这一轮仍会走默认提示词。
                            </p>
                        )}
                    </div>

                    {/* 已导入列表 */}
                    <div className="space-y-2">
                        {loading && (
                            <div className="flex items-center gap-2 px-1 py-3 text-[11px] text-muted-foreground">
                                <Loader2 className="size-3.5 animate-spin" />
                                正在加载…
                            </div>
                        )}

                        {!loading && presets.length === 0 && (
                            <p className="px-1 py-3 text-[11px] text-muted-foreground">
                                还没有导入过预设。下面粘一份酒馆的预设 JSON 试试。
                            </p>
                        )}

                        {presets.map((preset) => {
                            const active = preset.id === activePresetId;
                            const expanded = detailId === preset.id;
                            return (
                                <div
                                    key={preset.id}
                                    className={cn(
                                        "rounded-xl border transition-colors",
                                        active ? "border-primary/40 bg-primary/5" : "bg-card"
                                    )}
                                >
                                    <div className="flex items-center gap-3 px-3 py-2.5">
                                        <FileJson className="size-4 shrink-0 text-muted-foreground" />

                                        <button
                                            type="button"
                                            onClick={() => toggleExpand(preset)}
                                            aria-expanded={expanded}
                                            aria-label={expanded ? "收起条目" : "展开条目"}
                                            className="min-w-0 flex-1 cursor-pointer text-left"
                                        >
                                            <div className="flex items-center gap-1.5">
                                                <span className="truncate text-xs font-medium">{preset.name}</span>
                                                {active && (
                                                    <span className="inline-flex items-center gap-0.5 rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] text-primary">
                                                        <Check className="size-2.5" />
                                                        使用中
                                                    </span>
                                                )}
                                            </div>
                                            <p className="mt-0.5 truncate text-[10px] text-muted-foreground">
                                                {preset.content.length} 字 · 导入于 {formatRelative(preset.created_at)}
                                            </p>
                                        </button>

                                        <button
                                            type="button"
                                            onClick={() => toggleExpand(preset)}
                                            aria-label={expanded ? "收起条目" : "展开条目"}
                                            className="shrink-0 rounded-lg p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                                        >
                                            {expanded && detailLoading ? (
                                                <Loader2 className="size-3.5 animate-spin" />
                                            ) : (
                                                <ChevronDown
                                                    className={cn(
                                                        "size-3.5 transition-transform",
                                                        expanded && "rotate-180"
                                                    )}
                                                />
                                            )}
                                        </button>

                                        <button
                                            type="button"
                                            onClick={() => handleBind(preset.id)}
                                            disabled={!threadId || active || binding !== null}
                                            className="shrink-0 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-colors hover:bg-accent disabled:opacity-50"
                                        >
                                            {binding === preset.id ? "应用中…" : active ? "已应用" : "应用到当前会话"}
                                        </button>

                                        <button
                                            type="button"
                                            onClick={() => handleDelete(preset.id)}
                                            disabled={deleting !== null}
                                            className="shrink-0 rounded-lg p-1.5 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive disabled:opacity-50"
                                            aria-label={`删除 ${preset.name}`}
                                        >
                                            {deleting === preset.id ? (
                                                <Loader2 className="size-3.5 animate-spin" />
                                            ) : (
                                                <Trash2 className="size-3.5" />
                                            )}
                                        </button>
                                    </div>

                                    {expanded && (
                                        <div className="border-t px-3 py-2.5">
                                            {detail ? (
                                                <>
                                                    <div className="mb-1.5 flex items-center justify-between gap-2 text-[10px] text-muted-foreground">
                                                        <span>
                                                            已启用 {detail.blocks.filter((block) => block.enabled).length}/
                                                            {detail.blocks.length} 条 · {detail.chars} 字
                                                        </span>
                                                        <span className="hidden sm:inline">关掉的条目不进系统提示词</span>
                                                    </div>
                                                    <div className="scroll-slim max-h-72 space-y-1 overflow-y-auto pr-0.5">
                                                        {detail.blocks.map((block) => (
                                                            <div
                                                                key={block.identifier}
                                                                className={cn(
                                                                    "flex items-center gap-2 rounded-lg px-2 py-1.5 transition-opacity",
                                                                    block.enabled ? "bg-muted/40" : "opacity-50"
                                                                )}
                                                            >
                                                                <span className="flex min-w-0 flex-1 items-center gap-1.5">
                                                                    <span className="truncate text-[11px]" title={block.name}>
                                                                        {block.name}
                                                                    </span>
                                                                    {!block.default_enabled && (
                                                                        <span className="shrink-0 rounded-full bg-muted px-1.5 py-0.5 text-[9px] text-muted-foreground">
                                                                            默认关
                                                                        </span>
                                                                    )}
                                                                </span>
                                                                <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground">
                                                                    {block.chars} 字
                                                                </span>
                                                                <button
                                                                    type="button"
                                                                    onClick={() => handleToggleBlock(block)}
                                                                    disabled={toggling !== null}
                                                                    aria-label={block.enabled ? `关闭 ${block.name}` : `启用 ${block.name}`}
                                                                    className={cn(
                                                                        "flex h-4 w-7 shrink-0 items-center rounded-full p-0.5 transition-colors disabled:opacity-60",
                                                                        block.enabled ? "bg-primary" : "bg-muted-foreground/25"
                                                                    )}
                                                                >
                                                                    <span
                                                                        className={cn(
                                                                            "size-3 rounded-full bg-background shadow-sm transition-transform",
                                                                            block.enabled && "translate-x-3"
                                                                        )}
                                                                    />
                                                                </button>
                                                            </div>
                                                        ))}
                                                    </div>
                                                </>
                                            ) : (
                                                <div className="flex items-center gap-2 py-1 text-[11px] text-muted-foreground">
                                                    <Loader2 className="size-3.5 animate-spin" />
                                                    正在加载条目…
                                                </div>
                                            )}
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                    </div>

                    {/* 导入 */}
                    <div className="mt-5 border-t pt-4">
                        <div className="mb-2 flex items-center justify-between">
                            <h3 className="text-xs font-medium">导入酒馆预设</h3>
                            <button
                                type="button"
                                onClick={() => fileRef.current?.click()}
                                className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                            >
                                <Upload className="size-3" />
                                选择 .json
                            </button>
                            <input
                                ref={fileRef}
                                type="file"
                                accept=".json,application/json"
                                onChange={handleFile}
                                className="hidden"
                            />
                        </div>

                        <input
                            value={name}
                            onChange={(event) => setName(event.target.value)}
                            maxLength={100}
                            placeholder="预设名称，例如：温和讲解风格"
                            className="w-full rounded-lg border bg-card px-3 py-2 text-xs outline-none transition-colors focus:border-primary focus:ring-2 focus:ring-primary/10"
                        />

                        <textarea
                            value={raw}
                            onChange={(event) => setRaw(event.target.value)}
                            rows={5}
                            spellCheck={false}
                            placeholder='把 preset.json 的内容粘到这里，或者点右上角「选择 .json」'
                            className="mt-2 w-full resize-y rounded-lg border bg-card px-3 py-2 font-mono text-[11px] leading-relaxed outline-none transition-colors focus:border-primary focus:ring-2 focus:ring-primary/10"
                        />

                        <div className="mt-2 flex flex-wrap items-center gap-2">
                            <button
                                type="button"
                                onClick={handleImport}
                                disabled={importing}
                                className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground transition-transform active:scale-[0.985] disabled:opacity-60"
                            >
                                {importing ? <Loader2 className="size-3.5 animate-spin" /> : <FileJson className="size-3.5" />}
                                {importing ? "解析中…" : "导入"}
                            </button>
                            <span className="text-[10px] text-muted-foreground">
                                收 system 与 user 条目；角色卡、世界书会跳过
                            </span>
                        </div>

                        {feedback && (
                            <div className="mt-3 rounded-lg border border-primary/25 bg-primary/5 px-3 py-2">
                                <p className="text-[11px] font-medium">
                                    「{feedback.name}」导入成功：解析出 {feedback.content.length} 字
                                </p>
                                {feedback.skipped.length > 0 && (
                                    <p className="mt-1 text-[10px] leading-relaxed text-muted-foreground">
                                        跳过 {feedback.skipped.length} 项：{feedback.skipped.slice(0, 4).join("、")}
                                        {feedback.skipped.length > 4 ? " 等" : ""}
                                    </p>
                                )}
                                {feedback.content.length > 12000 && (
                                    <p className="mt-1 text-[10px] leading-relaxed text-waiting-foreground">
                                        这份预设偏长，每轮大约多消耗 {Math.round((feedback.content.length * 0.8) / 1000)}k
                                        token，也会挤压检索结果的位置，建议精简后再用。
                                    </p>
                                )}
                            </div>
                        )}
                    </div>

                    {error && (
                        <p className="mt-3 rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2 text-[11px] leading-relaxed text-destructive">
                            {error}
                        </p>
                    )}
                </div>
            </div>
        </div>
    );
}
