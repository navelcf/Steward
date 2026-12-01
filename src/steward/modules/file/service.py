# 上传的全部业务逻辑：校验、生成安全文件名、分块落盘、抽文本、算字数。

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile

from steward.core.config import APP_ROOT
from steward.core.logging import get_logger
from steward.modules.file.schemas import FileOut  # 出参规范

logger = get_logger(__name__)
# 上传和前面操作数据库可不一样！失败原因有很多！需要日志抛出来！

STORAGE_ROOT = (APP_ROOT / "storage").resolve()  # 保存路径
MAX_FILE_SIZE = 50 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
TOKEN_FACTOR = 0.75

# 图片文件常量
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
# 文档 50MB，图片收紧到 10MB：base64 后膨胀 1/3，再大请求体就很慢了
IMAGE_MAX_SIZE = 10 * 1024 * 1024
ALLOWED_SUFFIXES = {".docx", ".pdf", ".md", ".txt"} | IMAGE_SUFFIXES



# 业务异常；router 负责把它们翻成 HTTP 状态码，service 自己不认识 HTTP。
class UnsupportedFileError(Exception):
    pass


class FileTooLargeError(Exception):
    pass


# `docx` 和 `pypdf` 是重库。`pypdf` 一导入要几十毫秒。需要的时候才导入！
# 按校验过的后缀选解析器；绝不用客户端传的 content_type 判断。
def extract_text(path: Path, suffix: str) -> str:
    if suffix == ".docx":
        from docx import Document

        return "\n".join(p.text for p in Document(str(path)).paragraphs)
    if suffix == ".pdf":
        from pypdf import PdfReader

        return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
        # 加密页或者图片页返回none
    return path.read_text(encoding="utf-8", errors="ignore")


# 不信任后缀和 Content-Type，只看文件头。图片格式由模型侧再判一次。
def _looks_like_image(head: bytes, suffix: str) -> bool:
    if suffix == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if suffix == ".gif":
        return head.startswith((b"GIF87a", b"GIF89a"))
    if suffix == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False



# 上传主流程：校验后缀 -> 生成安全文件名 -> 分块落盘 -> 抽文本 -> 返回元数据。
async def save_upload(file: UploadFile, user_id: int) -> FileOut:
    original_name = file.filename or ""
    suffix = Path(original_name).suffix.lower()
    # `pathlib.Path` 是 "路径字符串的解析工具"。你给它一个文件名，它能切出各个部分
    if suffix not in ALLOWED_SUFFIXES:
        raise UnsupportedFileError(f"不支持的文件类型：{suffix or '未知'}")

    file_id = str(uuid4())
    user_dir = (STORAGE_ROOT / str(user_id)).resolve()
    if not user_dir.is_relative_to(STORAGE_ROOT):
        # Path("E:/Steward/storage/../../etc/passwd").is_relative_to("E:/Steward/storage")  →  False
        # 这也太全面了，这谁能想到？E:/etc/passwd
        raise RuntimeError("非法的存储路径")
    user_dir.mkdir(parents=True, exist_ok=True)
    # `parents=True`：`storage` 和 `storage/4` 都不存在时，两层一起建
    # `exist_ok=True`：已经存在了不报错。

    target = (user_dir / f"{file_id}{suffix}").resolve()
    if not target.is_relative_to(STORAGE_ROOT):
        raise RuntimeError("非法的存储路径")
    # 双重校验

    size = 0
    created = False
    is_image = suffix in IMAGE_SUFFIXES
    limit = IMAGE_MAX_SIZE if is_image else MAX_FILE_SIZE
    try:
        # "xb" 是独占创建：万一 uuid 撞了已存在的文件，直接失败而不是覆盖别人的数据。
        with target.open("xb") as out:
            created = True
            while chunk := await file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > limit:
                    raise FileTooLargeError(
                        "图片超过 10MB" if is_image else "文件超过 50MB"
                    )
                out.write(chunk)

        if is_image:
            with target.open("rb") as fh:
                head = fh.read(16)
            if not _looks_like_image(head, suffix):
                raise UnsupportedFileError("图片内容与后缀不符")
            text = ""  # 图片不抽文本，交给多模态消息
        else:
            text = extract_text(target, suffix)
    except (FileTooLargeError, UnsupportedFileError):
        if created:
            target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        if created:
            target.unlink(missing_ok=True)
        raise RuntimeError("文件解析失败") from exc
    finally:
        await file.close()


    char_count = len(text)
    token_estimate = int(char_count * TOKEN_FACTOR)  # int向下取整，尽可能少报
    logger.info(
        "文件上传完成",
        user_id=user_id,
        file_id=file_id,
        suffix=suffix,
        size=size,
        char_count=char_count,
    )
    return FileOut(
        file_id=file_id,
        filename=original_name,
        suffix=suffix,
        size=size,
        char_count=char_count,
        token_estimate=token_estimate,
        kind="image" if is_image else "document",
    )
