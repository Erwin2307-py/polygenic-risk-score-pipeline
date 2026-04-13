'use client'
import { useState } from 'react'

const API = 'http://localhost:7861/compute_prs'

export default function TestUpload() {
  const [file, setFile] = useState(null)
  const [localPath, setLocalPath] = useState('')
  const [status, setStatus] = useState('Ready')
  const [result, setResult] = useState(null)
  const [ancestry, setAncestry] = useState('EUR')
  const [build, setBuild] = useState('auto')
  const [mode, setMode] = useState('fast')
  const [useLocalPath, setUseLocalPath] = useState(false)
  const [processing, setProcessing] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!file && !localPath.trim()) return

    setProcessing(true)
    setResult(null)

    const formData = new FormData()
    formData.append('ancestry', ancestry)
    formData.append('build', build)
    formData.append('imputation_mode', mode)

    if (useLocalPath && localPath.trim()) {
      setStatus(`Reading from local path: ${localPath}`)
      formData.append('local_path', localPath.trim())
      formData.append('original_filename', localPath.split(/[\\/]/).pop())
    } else if (file) {
      setStatus(`Uploading ${(file.size / 1024 / 1024).toFixed(1)} MB...`)
      formData.append('file', file)
      formData.append('original_filename', file.name)
    }

    try {
      const controller = new AbortController()
      const timeout = setTimeout(() => controller.abort(), 1800000) // 30 min

      const resp = await fetch(API, {
        method: 'POST',
        body: formData,
        signal: controller.signal,
      })
      clearTimeout(timeout)

      setStatus('Parsing response...')
      const data = await resp.json()
      setResult(data)

      if (data.status === 'success') {
        const m = data.metadata || {}
        setStatus(`Done! ${m.diseases_computed} diseases, ${m.variant_count?.toLocaleString()} variants, ${m.processing_time_seconds}s`)
      } else {
        setStatus(`Error: ${data.message}`)
      }
    } catch (err) {
      setStatus(err.name === 'AbortError' ? 'Timeout (30 min)' : `Error: ${err.message}`)
    } finally {
      setProcessing(false)
    }
  }

  const riskColor = (cat) => ({
    'High': '#dc2626', 'Elevated': '#ea580c', 'Average': '#ca8a04', 'Low': '#16a34a', 'Very Low': '#059669'
  }[cat] || '#666')

  const canSubmit = (useLocalPath ? localPath.trim() : file) && !processing

  return (
    <div style={{ padding: '40px 20px', fontFamily: 'system-ui', maxWidth: 800, margin: '0 auto' }}>
      <h1 style={{ marginBottom: 4 }}>PRS Calculator</h1>
      <p style={{ color: '#666', fontSize: 14, marginTop: 0 }}>
        Local API at {API}
      </p>

      <form onSubmit={handleSubmit}>
        {/* Input mode toggle */}
        <div style={{ display: 'flex', gap: 0, marginBottom: 20, borderRadius: 8, overflow: 'hidden', border: '2px solid #e2e8f0' }}>
          <button type="button" onClick={() => setUseLocalPath(false)}
            style={{ flex: 1, padding: '10px 16px', border: 'none', cursor: 'pointer', fontWeight: 600, fontSize: 14,
              background: !useLocalPath ? '#2563eb' : '#f8fafc', color: !useLocalPath ? 'white' : '#64748b' }}>
            Upload File
          </button>
          <button type="button" onClick={() => setUseLocalPath(true)}
            style={{ flex: 1, padding: '10px 16px', border: 'none', cursor: 'pointer', fontWeight: 600, fontSize: 14,
              background: useLocalPath ? '#2563eb' : '#f8fafc', color: useLocalPath ? 'white' : '#64748b' }}>
            Local File Path (for large files)
          </button>
        </div>

        {/* File input */}
        {useLocalPath ? (
          <div style={{ marginBottom: 16 }}>
            <label style={{ fontWeight: 600, display: 'block', marginBottom: 6 }}>File path on this computer</label>
            <input
              type="text"
              value={localPath}
              onChange={(e) => setLocalPath(e.target.value)}
              placeholder="C:\Users\...\my_imputed.vcf.gz"
              style={{ width: '100%', padding: '10px 12px', border: '2px solid #e2e8f0', borderRadius: 8, fontSize: 14, boxSizing: 'border-box' }}
            />
            <p style={{ fontSize: 12, color: '#888', margin: '4px 0 0' }}>
              File is read directly from disk — no upload needed. Supports VCF, VCF.gz, 23andMe, AncestryDNA, GTC, IDAT. Up to any size.
            </p>
          </div>
        ) : (
          <div style={{ marginBottom: 16 }}>
            <label style={{ fontWeight: 600, display: 'block', marginBottom: 6 }}>DNA File (max 500 MB)</label>
            <input
              type="file"
              accept=".txt,.csv,.tsv,.vcf,.vcf.gz,.gz,.gtc,.idat"
              onChange={(e) => { setFile(e.target.files[0]); setResult(null); }}
              style={{ display: 'block' }}
            />
            {file && <p style={{ color: '#555', fontSize: 13, margin: '4px 0' }}>{file.name} — {(file.size/1024/1024).toFixed(1)} MB</p>}
          </div>
        )}

        {/* Options */}
        <div style={{ display: 'flex', gap: 16, marginBottom: 20, flexWrap: 'wrap' }}>
          <div>
            <label style={{ fontWeight: 600, fontSize: 13 }}>Ancestry</label>
            <select value={ancestry} onChange={(e) => setAncestry(e.target.value)}
              style={{ display: 'block', marginTop: 4, padding: '8px 12px', borderRadius: 6, border: '1px solid #ddd' }}>
              <option value="EUR">European</option>
              <option value="AFR">African</option>
              <option value="EAS">East Asian</option>
              <option value="SAS">South Asian</option>
              <option value="AMR">Latino/Admixed</option>
            </select>
          </div>
          <div>
            <label style={{ fontWeight: 600, fontSize: 13 }}>Genome Build</label>
            <select value={build} onChange={(e) => setBuild(e.target.value)}
              style={{ display: 'block', marginTop: 4, padding: '8px 12px', borderRadius: 6, border: '1px solid #ddd' }}>
              <option value="auto">Auto-detect</option>
              <option value="GRCh37">GRCh37 (hg19)</option>
              <option value="GRCh38">GRCh38 (hg38)</option>
            </select>
          </div>
          <div>
            <label style={{ fontWeight: 600, fontSize: 13 }}>Imputation</label>
            <select value={mode} onChange={(e) => setMode(e.target.value)}
              style={{ display: 'block', marginTop: 4, padding: '8px 12px', borderRadius: 6, border: '1px solid #ddd' }}>
              <option value="fast">Fast (no imputation)</option>
              <option value="local_imputation">Local BEAGLE</option>
              <option value="michigan_imputation">Michigan Server</option>
            </select>
          </div>
        </div>

        <button type="submit" disabled={!canSubmit}
          style={{ padding: '12px 28px', fontSize: 16, cursor: canSubmit ? 'pointer' : 'not-allowed',
            background: canSubmit ? '#2563eb' : '#94a3b8', color: 'white', border: 'none', borderRadius: 8, fontWeight: 600 }}>
          {processing ? 'Processing...' : 'Compute PRS'}
        </button>
      </form>

      {/* Status */}
      <div style={{ marginTop: 20, padding: 14, borderRadius: 8,
        background: status.includes('Error') ? '#fee2e2' : status.includes('Done') ? '#dcfce7' : '#f1f5f9',
        color: status.includes('Error') ? '#991b1b' : status.includes('Done') ? '#166534' : '#334155' }}>
        <strong>Status:</strong> {status}
      </div>

      {/* Results table */}
      {result?.status === 'success' && (
        <div style={{ marginTop: 20 }}>
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 16 }}>
            <div style={{ background: '#f0f9ff', padding: '10px 16px', borderRadius: 8, fontSize: 13 }}>
              <strong>{result.metadata.variant_count?.toLocaleString()}</strong> variants
            </div>
            <div style={{ background: '#f0f9ff', padding: '10px 16px', borderRadius: 8, fontSize: 13 }}>
              <strong>{result.metadata.diseases_computed}</strong> diseases
            </div>
            <div style={{ background: '#f0f9ff', padding: '10px 16px', borderRadius: 8, fontSize: 13 }}>
              <strong>{result.metadata.processing_time_seconds}s</strong> processing
            </div>
            <div style={{ background: '#f0f9ff', padding: '10px 16px', borderRadius: 8, fontSize: 13 }}>
              Build: <strong>{result.metadata.build}</strong>
            </div>
          </div>

          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ background: '#1e293b', color: 'white' }}>
                <th style={{ textAlign: 'left', padding: '8px 10px' }}>Disease</th>
                <th style={{ textAlign: 'right', padding: '8px 10px' }}>Percentile</th>
                <th style={{ textAlign: 'center', padding: '8px 10px' }}>Risk</th>
                <th style={{ textAlign: 'right', padding: '8px 10px' }}>Matched</th>
                <th style={{ textAlign: 'right', padding: '8px 10px' }}>Total</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(result.prs_results)
                .sort((a, b) => b[1].percentile - a[1].percentile)
                .map(([disease, d], i) => (
                <tr key={disease} style={{ background: i % 2 ? '#f8fafc' : 'white', borderBottom: '1px solid #e2e8f0' }}>
                  <td style={{ padding: '6px 10px' }}>{disease.replace(/_/g, ' ')}</td>
                  <td style={{ textAlign: 'right', padding: '6px 10px', fontWeight: 600 }}>{d.percentile?.toFixed(1)}%</td>
                  <td style={{ textAlign: 'center', padding: '6px 10px' }}>
                    <span style={{ color: riskColor(d.risk_category), fontWeight: 600, fontSize: 12 }}>
                      {d.risk_category}
                    </span>
                  </td>
                  <td style={{ textAlign: 'right', padding: '6px 10px', color: '#666' }}>{d.matched_variants?.toLocaleString()}</td>
                  <td style={{ textAlign: 'right', padding: '6px 10px', color: '#999' }}>{d.total_variants?.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {result?.status === 'error' && (
        <pre style={{ marginTop: 16, background: '#fee2e2', padding: 16, borderRadius: 8, fontSize: 12, overflow: 'auto' }}>
          {JSON.stringify(result, null, 2)}
        </pre>
      )}
    </div>
  )
}
