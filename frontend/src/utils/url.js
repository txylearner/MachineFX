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
