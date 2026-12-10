# Prompt for Google AI Studio

Update the existing Android project `mr-daaku/FultosAgentMicApp`. Work inside
its Kotlin and Jetpack Compose code. Inspect `AudioCaptureEngine.kt`,
`PcmFramer.kt`, `VoiceUtteranceController.kt`, `FultosLinkClient.kt`,
`FultosViewModel.kt`, and the existing unit and Link integration tests first.

The Windows agent already accepts PCM16 on Link v1, transcribes it locally,
and runs the resulting task. It sends a final transcript or a voice error
and clears the transcription status. Three short commands on the target PC
took 0.37–0.50 s from the mock client's release to transcript after warm-up.
The PC's STT timeout is 28 seconds.

1. In `VoiceUtteranceController`, use a 35-second client guard starting when
   `audio.stop` is successfully queued. Track it by the utterance ID. End it
   on the matching final `transcript`, a terminal voice error, explicit cancel
   or disconnect. A reply or status from an older desktop task must leave the
   current recording alone. Show clear labels for recording, transcribing,
   and running the PC task.
2. Keep the existing sample-aligned `PcmFramer` and PCM16 LE, mono, 16 kHz
   transport. Flush the last aligned frame before `audio.stop`, including
   for VAD. On cancel, discard the pending recording. Keep each capture and
   task tied to one utterance. The phone should display the transcript once.
   Sending its text back to the PC would execute the same task a second time.
3. Handle `BAD_MEDIA`, `AUDIO_BUSY`, `NO_SPEECH`, `NO_PROVIDER`, `STT_FAILED`,
   and `TIMEOUT` as recoverable recording outcomes. Preserve the paired socket.
   Reconnect using the existing backoff when the WebSocket actually drops.
4. Retain the existing `auto`, Hindi and English language choices. Add local
   timings using Android's monotonic clock for release-to-transcript and
   transcript-to-task status. Keep audio, keys and pairing URIs out of logs.
5. Add tests for two consecutive voice commands, an unrelated reply while
   transcribing, stale utterance IDs, nonfatal media error, successful results
   after 20 seconds, and the 35-second guard. Run Gradle tests and include the
   exact build and APK test steps.

Keep the existing QR pairing, LAN settings, screen view, and PTT and VAD modes.
Use the current Link v1 messages and make the Android patch compatible with the
Windows agent. Report any verification that needs a real phone.
