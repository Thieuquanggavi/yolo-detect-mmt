import { useEffect, useRef, useState } from 'react'
import { API_URL, detect, getJson } from './api.js'

const ACCEPT = 'image/jpeg,image/png,video/mp4'
const DEFAULT_LIMITS = { default_conf: 0.25, max_image_mb: 10, max_video_mb: 25, max_video_seconds: 10 }

const seconds = (ms) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`)
const percent = (v) => `${Math.round(v * 100)}%`

function kindOf(file) {
  if (file.type === 'video/mp4') return 'video'
  if (file.type === 'image/jpeg' || file.type === 'image/png') return 'image'
  return null
}

function checkFile(file, limits) {
  const kind = kindOf(file)
  if (!kind) return 'Chỉ nhận ảnh JPG, JPEG, PNG hoặc video MP4.'
  const max = kind === 'image' ? limits.max_image_mb : limits.max_video_mb
  if (file.size > max * 1024 * 1024) {
    return `File nặng ${(file.size / 1048576).toFixed(1)} MB, vượt giới hạn ${max} MB.`
  }
  return null
}

export default function App() {
  const [limits, setLimits] = useState(DEFAULT_LIMITS)
  const [server, setServer] = useState('checking')
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [conf, setConf] = useState(DEFAULT_LIMITS.default_conf)
  const [phase, setPhase] = useState('idle') // idle | working
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef(null)
  const abort = useRef(null)

  // Hỏi /health tới khi backend trả lời: gói miễn phí trên cloud cần thời gian khởi động nguội.
  useEffect(() => {
    let stopped = false
    let timer
    async function poll() {
      try {
        await getJson('/health')
        const cfg = await getJson('/api/config')
        if (stopped) return
        setLimits(cfg)
        setConf(cfg.default_conf)
        setServer('ready')
      } catch {
        if (stopped) return
        setServer('waiting')
        timer = setTimeout(poll, 4000)
      }
    }
    poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [])

  function choose(next) {
    if (!next) return
    setResult(null)
    const problem = checkFile(next, limits)
    setError(problem ? { message: problem } : null)
    if (preview) URL.revokeObjectURL(preview)
    setFile(problem ? null : next)
    setPreview(problem ? null : URL.createObjectURL(next))
  }

  async function submit() {
    abort.current = new AbortController()
    setPhase('working')
    setProgress(0)
    setError(null)
    setResult(null)
    try {
      setResult(await detect(kindOf(file), file, conf, { onProgress: setProgress, signal: abort.current.signal }))
    } catch (e) {
      if (e.name !== 'AbortError') setError(e)
    } finally {
      setPhase('idle')
    }
  }

  const working = phase === 'working'
  const kind = file && kindOf(file)

  return (
    <div className="page">
      <header>
        <h1>YOLO Detect</h1>
        <p className={`server ${server}`} role="status">
          {server === 'ready' && `Backend sẵn sàng, mô hình ${limits.model}`}
          {server === 'checking' && 'Đang kiểm tra backend'}
          {server === 'waiting' && 'Backend chưa trả lời, đang thử lại (có thể mất khoảng 1 phút nếu vừa ngủ)'}
        </p>
      </header>

      <section className="controls" aria-label="Chọn file và ngưỡng">
        <label
          className={`drop ${dragging ? 'over' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragging(false)
            if (!working) choose(e.dataTransfer.files[0])
          }}
        >
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            disabled={working}
            onChange={(e) => {
              choose(e.target.files[0])
              e.target.value = ''
            }}
          />
          <strong>{file ? file.name : 'Chọn hoặc kéo thả ảnh, video'}</strong>
          <span>
            {file
              ? `${(file.size / 1048576).toFixed(2)} MB. Bấm để đổi file khác`
              : `JPG, PNG tối đa ${limits.max_image_mb} MB. MP4 tối đa ${limits.max_video_mb} MB, ${limits.max_video_seconds} giây`}
          </span>
        </label>

        <div className="conf">
          <label htmlFor="conf">
            Ngưỡng độ tin cậy <output>{conf.toFixed(2)}</output>
          </label>
          <input
            id="conf"
            type="range"
            min="0.05"
            max="0.95"
            step="0.05"
            value={conf}
            disabled={working}
            onChange={(e) => setConf(Number(e.target.value))}
          />
          <small>Chỉ giữ các khung có độ tin cậy từ mức này trở lên.</small>
        </div>

        {working ? (
          <button type="button" className="secondary" onClick={() => abort.current.abort()}>
            Huỷ
          </button>
        ) : (
          <button type="button" disabled={!file} onClick={submit}>
            Phát hiện
          </button>
        )}
      </section>

      {error && (
        <p className="error" role="alert">
          {error.status && <b>Lỗi {error.status}. </b>}
          {error.message}
        </p>
      )}

      <main className="stage">
        <figure>
          <figcaption>Gốc</figcaption>
          <div className="frame">
            {preview && kind === 'image' && <img src={preview} alt="Ảnh đã chọn" />}
            {preview && kind === 'video' && <video src={preview} controls muted playsInline />}
            {!preview && <p>Ảnh hoặc video bạn chọn sẽ hiện ở đây.</p>}
          </div>
        </figure>
        <figure>
          <figcaption>Kết quả</figcaption>
          <div className="frame" aria-busy={working}>
            {working && (
              <div className="busy" role="status">
                <progress value={progress < 1 ? progress : undefined} />
                <p>{progress < 1 ? `Đang gửi lên ${percent(progress)}` : 'Đã gửi xong, YOLO đang xử lý'}</p>
              </div>
            )}
            {result?.annotated_image && <img src={result.annotated_image} alt="Ảnh đã vẽ khung" />}
            {result?.video_url && <video src={API_URL + result.video_url} controls autoPlay muted loop playsInline />}
            {!working && !result && <p>Kết quả có vẽ khung sẽ hiện ở đây.</p>}
          </div>
        </figure>
      </main>

      {result && <Report result={result} />}

      <footer>
        Kết quả do mô hình dự đoán nên có thể sai hoặc sót. Mô hình chỉ nhận biết 80 lớp đối tượng của bộ dữ liệu COCO.
      </footer>
    </div>
  )
}

function Report({ result }) {
  const isVideo = Boolean(result.video_url)
  return (
    <section className="report" aria-label="Chi tiết kết quả">
      <div>
        <h2>{isVideo ? 'Đối tượng trong video' : `${result.count} đối tượng`}</h2>
        {isVideo ? <VideoTable result={result} /> : <ImageTable result={result} />}
      </div>
      <div>
        <h2>Thời gian của request</h2>
        <Timing timing={result.timing} />
        <p className="note">
          YOLO tính trong {seconds(result.inference_ms)}
          {isVideo && ` cho ${result.frames_inferred} khung hình (video ${result.duration_s} giây)`}, nằm trong phần
          server xử lý. Phần gửi lên gồm cả độ trễ mạng.
        </p>
        {isVideo && (
          <a className="download" href={API_URL + result.video_url} download="ket-qua.mp4">
            Tải video kết quả
          </a>
        )}
      </div>
    </section>
  )
}

function Timing({ timing }) {
  const parts = [
    ['upload', 'Gửi lên', timing.upload],
    ['server-part', 'Server xử lý', timing.server],
    ['download-part', 'Nhận về', timing.download],
  ]
  return (
    <>
      <div className="bar" aria-hidden="true">
        {parts.map(([id, , ms]) => (
          <i key={id} className={id} style={{ flexGrow: Math.max(ms, 1) }} />
        ))}
      </div>
      <dl>
        {parts.map(([id, label, ms]) => (
          <div key={id}>
            <dt className={id}>{label}</dt>
            <dd>{seconds(ms)}</dd>
          </div>
        ))}
      </dl>
    </>
  )
}

function ImageTable({ result }) {
  if (result.count === 0) return <p className="note">Không có đối tượng nào đạt ngưỡng. Thử hạ ngưỡng xuống.</p>
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Lớp</th>
            <th>Độ tin cậy</th>
            <th>Khung (x1, y1, x2, y2)</th>
          </tr>
        </thead>
        <tbody>
          {result.detections.map((d, i) => (
            <tr key={i}>
              <td>{d.class_name}</td>
              <td>{percent(d.confidence)}</td>
              <td>{[d.box.x1, d.box.y1, d.box.x2, d.box.y2].map(Math.round).join(', ')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function VideoTable({ result }) {
  const rows = Object.entries(result.detections_by_class)
  if (rows.length === 0) return <p className="note">Không có đối tượng nào đạt ngưỡng. Thử hạ ngưỡng xuống.</p>
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Lớp</th>
            <th>Nhiều nhất trong một khung</th>
            <th>Tổng lượt phát hiện</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, total]) => (
            <tr key={name}>
              <td>{name}</td>
              <td>{result.max_per_frame[name]}</td>
              <td>{total}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">Tổng lượt đếm lặp lại cùng một vật ở nhiều khung hình, không phải số vật khác nhau.</p>
    </div>
  )
}
