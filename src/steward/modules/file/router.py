from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
# 注意，UploadFile,File是fastapi自带的，用于处理文件上传
# 必须要有python-multipart依赖

from steward.common.deps import get_current_user
from steward.modules.auth.models import User
from steward.modules.file.schemas import FileOut
from steward.modules.file.service import FileTooLargeError, UnsupportedFileError, save_upload


# 取回图片
from fastapi.responses import FileResponse

from steward.modules.chat.service import DocumentNotFoundError, resolve_document
from steward.modules.file.service import IMAGE_SUFFIXES



# prefix 写全；main.py 里 include_router 不要再叠 prefix。
router = APIRouter(prefix="/api/v1/files", tags=["file"])


# multipart/form-data，字段名 file；必须登录，目录按 user_id 隔离。
@router.post("", response_model=FileOut, status_code=201)
async def upload_file(
    file: UploadFile = File(...),  # 这玩意就是请求体，... 表示"必填"
    current_user: User = Depends(get_current_user),
) -> FileOut:
    try:
        return await save_upload(file, current_user.id)
    except UnsupportedFileError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except FileTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc


# 取自己的文件；图片内联显示，其它类型强制下载。
# 注意：resolve_document 现在住在 chat.service，这里跨模块引用了它。
# 以后重构可以把它挪到 file.service，那是更合理的位置。
# 这个接口必须登录。前端用 fetch 带 Bearer 取回 blob，
# 再转成本地 object URL 给 <img> 用——<img src> 本身带不了 Authorization 头。
@router.get("/{file_id}")
async def download_file(
    file_id: str,
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    try:
        path = resolve_document(file_id, current_user.id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "文件不存在") from exc

    suffix = path.suffix.lower()
    is_image = suffix in IMAGE_SUFFIXES
    media_type = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "application/octet-stream")

    return FileResponse(
        # `FileResponse` 是 Starlette 写的类，它内部的 `__call__` 大致做的事是
        # 因此 “服务器向浏览器发送图片数据” 这件事，
        # 就是那个 while 循环在把 64KB 一块的数据写进 socket。你没看到它，是因为它被封装进了 `FileResponse`。
        path,
        media_type=media_type,
        headers={
            # 图片直接显示；文档强制下载，避免浏览器把 HTML 当页面渲染
            "Content-Disposition": f'{"inline" if is_image else "attachment"}; filename="{path.name}"',
            # 不让浏览器猜类型：伪装成图片的 HTML 不会被当页面执行
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=600",
        },
    )