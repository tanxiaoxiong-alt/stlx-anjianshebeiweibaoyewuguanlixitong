import { ElMessage } from 'element-plus'

function filenameFromHeader(header) {
  if (!header) return ''
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header)
  if (star) {
    try {
      return decodeURIComponent(star[1])
    } catch { /* 忽略解码失败 */ }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header)
  return plain ? plain[1] : ''
}

/**
 * 保存 Blob：优先弹出系统「另存为」窗口（File System Access API），
 * 浏览器不支持时回退为普通下载。
 */
export async function saveBlob(blob, name, opts = {}) {
  const { description = '文件', mime = '', ext = '' } = opts
  if (window.showSaveFilePicker) {
    try {
      const types = mime && ext
        ? [{ description, accept: { [mime]: [ext] } }]
        : undefined
      const handle = await window.showSaveFilePicker({ suggestedName: name, types })
      const writable = await handle.createWritable()
      await writable.write(blob)
      await writable.close()
      ElMessage.success(`已保存：${handle.name}`)
      return true
    } catch (err) {
      if (err && (err.name === 'AbortError' || err.name === 'SecurityError')) {
        return false // 用户取消
      }
    }
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 3000)
  ElMessage.success(`已下载：${name}`)
  return true
}

/** 从接口拉取文件并交给 saveBlob（会弹出保存位置选择） */
export async function downloadFromUrl(url, fallbackName, opts = {}) {
  const res = await fetch(url, { credentials: 'same-origin' })
  if (res.status === 401) {
    window.location.href = '/login'
    return false
  }
  if (!res.ok) {
    ElMessage.error('导出失败，请稍后重试')
    return false
  }
  const blob = await res.blob()
  const name = filenameFromHeader(res.headers.get('content-disposition'))
    || fallbackName
  return saveBlob(blob, name, opts)
}

export function timeStamp() {
  const d = new Date()
  const p = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_`
    + `${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
}
