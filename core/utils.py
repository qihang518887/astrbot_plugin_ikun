def parse_send_mode(val: str | None) -> list[str] | None:
    """解析发送模式字符串为模式列表（例如 ['record']、['file']）。
    若为空或无法识别，返回 None（表示使用插件默认配置）。
    """
    if not val:
        return None
    v = str(val).strip().lower()
    if not v:
        return None

    # 包含关键字匹配（优先匹配文件类关键词）
    if any(k in v for k in ["file", "文件", "mp3", "文档"]):
        return ["file"]
    if any(k in v for k in ["record", "voice", "语音", "录音"]):
        return ["record"]
    if any(k in v for k in ["text", "文本", "文字", "链接", "link", "url"]):
        return ["text"]

    return None
