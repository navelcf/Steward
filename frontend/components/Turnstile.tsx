"use client";

// Cloudflare Turnstile 的薄封装。
// 只负责：加载脚本、渲染 widget、把 token 交给父组件、暴露 reset。
// 判定逻辑全在后端，前端不做任何"看起来通过了"的判断。
import { useEffect, useRef } from "react";

type TurnstileApi = {
    render: (element: HTMLElement, options: Record<string, unknown>) => string;
    reset: (widgetId?: string) => void;
    remove: (widgetId?: string) => void;
};

declare global {
    interface Window {
        turnstile?: TurnstileApi;
    }
}

// 父组件通过这个句柄在提交后重置 widget
export type TurnstileHandle = { reset: () => void };

type Props = {
    siteKey: string;
    // 必须和后端 TURNSTILE_ACTION 一致，否则后端会拒绝
    action: string;
    onToken: (token: string | null) => void;
    // 用结构化类型而不是 React.RefObject：不同版本的 @types/react 对 current 的只读性定义不一样
    handleRef: { current: TurnstileHandle | null };
    className?: string;
};

const SCRIPT_ID = "cf-turnstile-script";

// 脚本只加载一次：多个组件实例、多次挂载都复用同一个 promise
let scriptPromise: Promise<void> | null = null;

function loadScript(): Promise<void> {
    if (typeof window === "undefined") return Promise.resolve();
    if (window.turnstile) return Promise.resolve();
    if (scriptPromise) return scriptPromise;

    scriptPromise = new Promise<void>((resolve, reject) => {
        const existing = document.getElementById(SCRIPT_ID) as HTMLScriptElement | null;
        if (existing) {
            existing.addEventListener("load", () => resolve());
            existing.addEventListener("error", () => reject(new Error("Turnstile 脚本加载失败")));
            return;
        }

        const script = document.createElement("script");
        script.id = SCRIPT_ID;
        // render=explicit：由我们决定什么时候、渲染到哪里，不用它自动扫 class
        script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
        script.async = true;
        script.defer = true;
        script.onload = () => resolve();
        script.onerror = () => reject(new Error("Turnstile 脚本加载失败"));
        document.head.appendChild(script);
    });

    return scriptPromise;
}

export default function Turnstile({ siteKey, action, onToken, handleRef, className }: Props) {
    const containerRef = useRef<HTMLDivElement>(null);
    const widgetIdRef = useRef<string | null>(null);
    // 把回调放进 ref：它每次渲染都是新函数，放进依赖会导致 widget 反复销毁重建
    const onTokenRef = useRef(onToken);

    useEffect(() => {
        onTokenRef.current = onToken;
    }, [onToken]);

    useEffect(() => {
        if (!siteKey) return;
        let cancelled = false;

        loadScript()
            .then(() => {
                if (cancelled || !containerRef.current || !window.turnstile) return;

                widgetIdRef.current = window.turnstile.render(containerRef.current, {
                    sitekey: siteKey,
                    action,
                    theme: "auto",
                    language: "zh-cn",
                    callback: (token: string) => onTokenRef.current(token),
                    // token 300 秒过期：清掉，让用户知道要重新验证
                    "expired-callback": () => onTokenRef.current(null),
                    "error-callback": () => onTokenRef.current(null),
                });

                handleRef.current = {
                    reset: () => {
                        if (widgetIdRef.current && window.turnstile) {
                            window.turnstile.reset(widgetIdRef.current);
                            onTokenRef.current(null);
                        }
                    },
                };
            })
            .catch(() => {
                // 脚本被墙/断网：不阻断页面，交给后端判定（会返回"人机验证未通过"）
                onTokenRef.current(null);
            });

        return () => {
            cancelled = true;
            handleRef.current = null;
            if (widgetIdRef.current && window.turnstile) {
                window.turnstile.remove(widgetIdRef.current);
            }
            widgetIdRef.current = null;
        };
    }, [siteKey, action, handleRef]);

    // 没配 sitekey 就整体不渲染，本地开发可以只关后端开关
    if (!siteKey) return null;

    return <div ref={containerRef} className={className} />;
}
