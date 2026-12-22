// Rỗng = gọi cùng origin (nginx chuyển tiếp /api/). Trên cloud là URL HTTPS của backend.
export const API_URL = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')

export async function getJson(path) {
  const res = await fetch(API_URL + path)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

const FALLBACK = {
  413: 'File quá lớn, máy chủ từ chối nhận.',
  502: 'Backend chưa sẵn sàng, hãy thử lại sau ít phút.',
  503: 'Backend chưa sẵn sàng, hãy thử lại sau ít phút.',
  504: 'Backend xử lý quá lâu nên bị hết giờ chờ.',
}

function errorMessage(status, body) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join('; ')
  return FALLBACK[status] ?? 'Máy chủ trả về lỗi không rõ nội dung.'
}

/**
 * Upload bằng XMLHttpRequest vì fetch không cho biết tiến độ gửi.
 * Lưu ý về mạng: gắn sự kiện vào xhr.upload khiến trình duyệt gửi preflight OPTIONS khi khác origin.
 */
export function detect(kind, file, conf, { onProgress, signal }) {
  return new Promise((resolve, reject) => {
    const form = new FormData()
    form.append('file', file)
    form.append('conf', String(conf))

    const xhr = new XMLHttpRequest()
    const t = { start: performance.now() }
    xhr.open('POST', `${API_URL}/api/detect/${kind}`)
    xhr.responseType = 'json'
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
    xhr.upload.onload = () => onProgress(1)
    xhr.onreadystatechange = () => {
      if (xhr.readyState === XMLHttpRequest.HEADERS_RECEIVED) t.headers = performance.now()
    }
    xhr.onload = () => {
      const end = performance.now()
      if (xhr.status === 200 && xhr.response) {
        // Sự kiện upload của trình duyệt chỉ báo khoảng 100 ms một lần nên không đủ chính xác;
        // lấy thời gian tới byte đầu tiên trừ đi thời gian xử lý do server báo về.
        const server = xhr.response.server_ms
        resolve({
          ...xhr.response,
          timing: { upload: Math.max(0, t.headers - t.start - server), server, download: end - t.headers },
        })
      } else {
        const err = new Error(errorMessage(xhr.status, xhr.response))
        err.status = xhr.status
        reject(err)
      }
    }
    xhr.onerror = () =>
      reject(new Error('Không nhận được phản hồi. Backend có thể đang tắt, hoặc trình duyệt chặn vì CORS.'))
    xhr.onabort = () => reject(new DOMException('Đã huỷ', 'AbortError'))
    signal.addEventListener('abort', () => xhr.abort())
    xhr.send(form)
  })
}
