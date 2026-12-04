"""业务路由汇总：随货溯源文件专用路由先注册（含静态路径），通用资源路由兜底。"""
from __future__ import annotations

from app.routers import accompany_doc, resource

ROUTERS = [accompany_doc, resource]
