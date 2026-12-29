/** 只允许 http(s) 链接：把外部来源渲染成可点击链接前先校验协议，异常协议显示为纯文本。 */
export function safeHttpUrl(value) {
  try {
    const url = new URL(String(value || ''))
    if (url.protocol === 'http:' || url.protocol === 'https:') return url.href
  } catch {
    /* 非法 URL 不渲染链接 */
  }
  return ''
}

/**
 * 只允许站内绝对路径（用于登录后的 redirect 参数，防止开放重定向）。
 * 拒绝 //evil.com、/\evil.com、javascript: 等；不以 / 开头一律丢弃。
 */
export function safeInternalPath(value) {
  if (typeof value !== 'string') return ''
  const raw = value.trim()
  if (!raw.startsWith('/') || raw.startsWith('//')) return ''
  if (raw.includes('\\') || /[\u0000-\u001f\u007f]/.test(raw)) return ''
  return raw
}
