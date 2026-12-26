# Recording a screen region to MP4 on Windows from .NET

A desktop app can record short H.264 clips of a screen rectangle with nothing external installed:
Windows.Graphics.Capture streams the monitor, D3D11 crops each frame on the GPU, and `MediaTranscoder`
encodes from a `MediaStreamSource`. The crop-stage repo's `RegionRecorder.cs` and `CaptureInterop.cs` are
the worked example, from a WinForms tray app using Vortice.Direct3D11.

## Project setup

- **Target a Windows SDK TFM** new enough to project the capture APIs you call. The `IsBorderRequired`
  property needs build 20348's contract, so the example uses `net10.0-windows10.0.22621.0`, keeps
  `SupportedOSPlatformVersion` at `10.0.19041.0`, and guards the call with
  `OperatingSystem.IsWindowsVersionAtLeast(10, 0, 20348)`.
- **The projection adds `Microsoft.Windows.SDK.NET.dll`**, about 27 MB in a framework-dependent release.
- **Calls into the interop interfaces need `AllowUnsafeBlocks`**, because they go through function
  pointers taken from the vtable.

## Capture

- **Use `Direct3D11CaptureFramePool.CreateFreeThreaded`.** The plain `Create` needs a `DispatcherQueue` on
  the calling thread, and a WinForms UI thread has none.
- **Get a monitor's capture item from `IGraphicsCaptureItemInterop`**, queried from the
  `Windows.Graphics.Capture.GraphicsCaptureItem` activation factory. Its `CreateForWindow` method is vtable
  slot 3 and `CreateForMonitor` slot 4.
- **Set `IsCursorCaptureEnabled = false` and `IsBorderRequired = false`.** An unpackaged Win32 app drops the
  yellow capture border without a consent prompt.
- **Frames arrive only when the monitor's content changes**, so the file has a variable frame rate. Rebase
  `SystemRelativeTime` to the first frame. At Stop, enqueue the last frame again with the stop time, or a
  clip of a static screen ends at its last change rather than when Stop was pressed.
- **Keep the app's own controls out with `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)`.**

## Crop and encode

- **Copy each frame into a texture of its own** (`CopySubresourceRegion` into a new `ID3D11Texture2D`). The
  pool reuses its two surfaces, and the encoder reads a sample later, on its own threads.
- **Call `ID3D11Multithread.SetMultithreadProtected(true)`.** Media Foundation uses the same device, and the
  crop's context calls need `Enter`/`Leave` around them.
- **Feed `MediaStreamSource` from a bounded queue.** Give it an uncompressed BGRA8 `VideoStreamDescriptor`,
  `BufferTime = TimeSpan.Zero`, and a `Starting` handler that calls `SetActualStartPosition(TimeSpan.Zero)`.
  The `SampleRequested` handler blocks on the queue, answers with
  `MediaStreamSample.CreateFromDirect3D11Surface`, and sets `Sample = null` to end the stream.
- **Profile:** `MediaEncodingProfile.CreateMp4(VideoEncodingQuality.Auto)` with `Audio = null`, then set
  `Width`, `Height`, `Bitrate`, `FrameRate` and `PixelAspectRatio` on `Video`. H.264 needs even dimensions,
  so trim an odd side by a pixel.
- **Software encoding is cheap at these sizes.** On a 32-thread desktop, a 1280×720 region took 1–2% of all
  processors (under two-thirds of one core), and a 300×300 region under 1%.
- **Log frames encoded against frames dropped** (queue full) when the file is finalized. A stalled encoder
  shows up there even when the file plays.

## Hardware encoding

**Set `MediaTranscoder.HardwareAccelerationEnabled = false` explicitly**: it defaults to true. The hardware
path failed here in two ways:

- **It rejects `CreateMp4`'s profile** at `PrepareMediaStreamSourceTranscodeAsync` with
  `MF_E_TRANSFORM_TYPE_NOT_SET` (0xC00D6D60). A profile built from `new MediaEncodingProfile()`, with
  `Container.Subtype` set to MPEG4 and `Video.Subtype` to H264, prepares on both paths. PowerToys ZoomIt's
  `VideoRecordingSession.cpp` builds its profile that way.
- **It stalled mid-recording in real use** on an RTX 3050 under Windows build 26300. Twenty controlled
  5-second runs had passed. Then a 6-second clip encoded 52 frames and dropped 243, because the transcoder
  stopped requesting samples, while the clips before and after it were fine.

10Lapse issue #8 (sven-borden/10Lapse, the same build, NVIDIA) reports intermittent black frames with this
design. It moved to `IMFSinkWriter` with an `IMFDXGIDeviceManager` on one `D3D11_CREATE_DEVICE_VIDEO_SUPPORT`
device, which it reports as reliable on the GPU. That route was not tried here.

## Testing a recorder on a live desktop

A dark stretch in a clip can be the screen itself, since other programs keep changing what is on it. Record
the same region with both pipelines at the same time and compare frames at matching timestamps. A stretch
present in both clips is screen content; only a difference between them points at a pipeline. In paired runs
of software against hardware encoding, frames differed by a mean of 0.6–1.9 on a 0–255 scale, and no clip
held black frames the other lacked.
