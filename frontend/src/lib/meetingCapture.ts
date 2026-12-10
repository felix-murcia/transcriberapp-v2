/**
 * Audio of a meeting held in another tab or app (Teams, Zoom, Meet…) mixed with the user's own microphone.
 * Desktop browsers only: getDisplayMedia does not exist on mobile.
 */
export interface MeetingCapture {
  stream: MediaStream
  /** Releases the shared tab, the microphone and the mixer. */
  stop: () => void
  /** True when the microphone could not be added (only the other participants will be heard). */
  withoutMic: boolean
}

export class NoSharedAudioError extends Error {}

export const canCaptureMeeting = (): boolean =>
  typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getDisplayMedia && typeof AudioContext !== 'undefined'

/** Calls onEnded when the user presses the browser's own "Stop sharing" button. */
export async function startMeetingCapture(onEnded: () => void): Promise<MeetingCapture> {
  // Chrome only offers "share audio" when video is requested too; the video track is dropped at once.
  const display = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true })
  display.getVideoTracks().forEach(t => t.stop())
  const shared = display.getAudioTracks()
  if (shared.length === 0) {
    display.getTracks().forEach(t => t.stop())
    throw new NoSharedAudioError()
  }

  let mic: MediaStream | null = null
  try {
    mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
  } catch {
    mic = null
  }

  const ctx = new AudioContext()
  const out = ctx.createMediaStreamDestination()
  ctx.createMediaStreamSource(new MediaStream(shared)).connect(out)
  if (mic) ctx.createMediaStreamSource(mic).connect(out)

  shared[0].addEventListener('ended', onEnded)

  return {
    stream: out.stream,
    withoutMic: mic === null,
    stop: () => {
      display.getTracks().forEach(t => t.stop())
      mic?.getTracks().forEach(t => t.stop())
      out.stream.getTracks().forEach(t => t.stop())
      ctx.close().catch(() => {})
    },
  }
}
