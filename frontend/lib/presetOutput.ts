// 把预设写作类模型的输出拆成「正文」和「内部过程」。
// 只做识别与拆分，不改数据库里的原文：用户随时可以切回原始输出。
//
// 约定来自这类预设的通用写法：最终回复从 <delivery> 开始，正文放 <main>，
// 审稿过程放 <review_cot>，验收台账放 <tail>。没有这些标签就原样返回。

export type OutputBlock = {
    tag: string;
    label: string;
    text: string;
};

export type SplitResult = {
    body: string;
    extras: OutputBlock[];
    // 是否发生了折叠；false 表示原文就是正文
    cleaned: boolean;
};

const LABELS: Record<string, string> = {
    review_cot: "审稿过程",
    tail: "验收台账",
    思考: "思考",
    摘要: "摘要",
    选项: "选项",
};

const TAG = String.raw`[\w\u4e00-\u9fa5]+`;

export function splitPresetOutput(raw: string, streaming = false): SplitResult {
    if (!raw) return { body: "", extras: [], cleaned: false };

    const mainOpen = raw.match(new RegExp(`<main(?:\\s[^>]*)?>`, "i"));
    let body: string;
    let outside: string;

    if (mainOpen) {
        const start = (mainOpen.index ?? 0) + mainOpen[0].length;
        const close = raw.toLowerCase().indexOf("</main>", start);
        // 流式时 </main> 还没到：正文就是「到当前为止」的内容，边生成边长
        body = close >= 0 ? raw.slice(start, close) : raw.slice(start);
        outside = raw.slice(0, mainOpen.index ?? 0) + (close >= 0 ? raw.slice(close + "</main>".length) : "");
    } else {
        const deliveryOpen = raw.match(/<delivery(?:\s[^>]*)?>/i);
        if (!deliveryOpen) {
            // 没有约定标签，原样显示
            return { body: raw, extras: [], cleaned: false };
        }
        const start = (deliveryOpen.index ?? 0) + deliveryOpen[0].length;
        const close = raw.toLowerCase().indexOf("</delivery>", start);
        body = close >= 0 ? raw.slice(start, close) : raw.slice(start);
        outside = raw.slice(0, deliveryOpen.index ?? 0) + (close >= 0 ? raw.slice(close + "</delivery>".length) : "");
    }

    const extras: OutputBlock[] = [];
    const re = new RegExp(`<(${TAG})(?:\\s[^>]*)?>([\\s\\S]*?)<\\/\\1>`, "gi");
    let match: RegExpExecArray | null;
    while ((match = re.exec(outside)) !== null) {
        const tag = match[1].toLowerCase();
        const text = match[2].trim();
        if (!text) continue;
        extras.push({ tag, label: LABELS[tag] ?? tag, text });
    }

    const cleanedBody = body.replace(new RegExp(`<\\/?(?:delivery|main)(?:\\s[^>]*)?>`, "gi"), "").trim();
    return {
        body: streaming ? body.replace(/^\s+/, "") : cleanedBody,
        extras,
        cleaned: extras.length > 0 || cleanedBody !== raw.trim(),
    };
}
