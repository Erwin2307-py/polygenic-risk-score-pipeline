import { NextResponse } from 'next/server'

const API_ENDPOINT = process.env.API_ENDPOINT || 'http://127.0.0.1:7861/compute_prs'

export async function POST(request) {
  try {
    // Forward the multipart form directly to the local API server
    const formData = await request.formData()

    const file = formData.get('file')
    if (!file) {
      return NextResponse.json(
        { status: 'error', message: 'No file provided' },
        { status: 400 }
      )
    }

    // Build a new FormData to forward
    const forwardForm = new FormData()
    forwardForm.append('file', file)
    forwardForm.append('original_filename', formData.get('original_filename') || file.name)
    forwardForm.append('ancestry', formData.get('ancestry') || 'EUR')
    forwardForm.append('imputation_mode', formData.get('imputation_mode') || 'fast')

    const response = await fetch(API_ENDPOINT, {
      method: 'POST',
      body: forwardForm,
    })

    if (!response.ok) {
      const text = await response.text()
      throw new Error(`API server error (${response.status}): ${text.slice(0, 300)}`)
    }

    const result = await response.json()

    if (result.status === 'error') {
      return NextResponse.json(result, { status: 422 })
    }

    return NextResponse.json(result)

  } catch (error) {
    console.error('Compute error:', error)
    return NextResponse.json(
      { status: 'error', message: error.message },
      { status: 500 }
    )
  }
}
