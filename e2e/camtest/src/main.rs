//! What RustDesk's server process does with the camera for one View Camera connection
//! (libs/scrap/src/common/camera.rs), on the same threads: the connection's worker thread lists the
//! cameras and opens each once for its resolution, the video service thread then opens it to capture.
//!
//! camtest <rounds> <frames> [hold-com] [quiet]
//! hold-com: the main thread keeps COM initialised, as the Flutter runner (main.cpp) does in the GUI
//! process, where the server of the portable version runs. `--server` has no such thread.
use nokhwa::{
    pixel_format::RgbAFormat,
    query,
    utils::{ApiBackend, CameraIndex, RequestedFormat, RequestedFormatType},
    Camera,
};
use std::{ffi::c_void, thread, time::Instant};

#[link(name = "kernel32")]
extern "system" {
    fn GetModuleHandleA(name: *const u8) -> *mut c_void;
    fn GetCurrentThreadId() -> u32;
}
#[link(name = "ole32")]
extern "system" {
    fn CoInitializeEx(reserved: *mut c_void, flags: u32) -> i32;
}

fn loaded() -> String {
    ["FrameServerClient.dll", "mfcore.dll", "mfreadwrite.dll", "mfplat.dll"]
        .iter()
        .map(|m| {
            let z = format!("{m}\0");
            let on = !unsafe { GetModuleHandleA(z.as_ptr()) }.is_null();
            format!("{}={}", m.trim_end_matches(".dll"), if on { "loaded" } else { "-" })
        })
        .collect::<Vec<_>>()
        .join(" ")
}

static QUIET: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

fn step(s: &str) {
    if QUIET.load(std::sync::atomic::Ordering::Relaxed) && !s.contains("FAILED") {
        return;
    }
    println!("  [{:>6}] {s}; {}", unsafe { GetCurrentThreadId() }, loaded());
}

fn create(index: &CameraIndex) -> Result<Camera, String> {
    Camera::new(
        index.clone(),
        RequestedFormat::new::<RgbAFormat>(RequestedFormatType::AbsoluteHighestResolution),
    )
    .map_err(|e| e.to_string())
}

fn login() -> usize {
    let cameras = match query(ApiBackend::Auto) {
        Ok(c) => c,
        Err(e) => {
            step(&format!("query FAILED: {e}"));
            return 0;
        }
    };
    step(&format!(
        "query: {} camera(s) {:?}",
        cameras.len(),
        cameras.iter().map(|c| c.human_name()).collect::<Vec<_>>()
    ));
    for info in &cameras {
        match create(info.index()) {
            Ok(cam) => {
                step(&format!("opened, {} {:?}", cam.resolution(), cam.frame_format()));
                drop(cam);
                step("dropped");
            }
            Err(e) => step(&format!("open FAILED: {e}")),
        }
    }
    if let Ok(cam) = create(&CameraIndex::Index(0)) {
        drop(cam);
        step("opened and dropped again (get_camera_resolution)");
    }
    let n = query(ApiBackend::Auto).map(|c| c.len()).unwrap_or(0);
    step(&format!("query: {n}"));
    n
}

fn capture(frames: usize) {
    let mut cam = match create(&CameraIndex::Index(0)) {
        Ok(c) => c,
        Err(e) => return step(&format!("capture: open FAILED: {e}")),
    };
    if let Err(e) = cam.open_stream() {
        return step(&format!("capture: open_stream FAILED: {e}"));
    }
    let t = Instant::now();
    let (mut ok, mut err, mut distinct, mut last) = (0, String::new(), 0, Vec::new());
    for _ in 0..frames {
        match cam.frame().and_then(|b| b.decode_image::<RgbAFormat>()) {
            Ok(img) => {
                ok += 1;
                if *img.as_raw() != last {
                    distinct += 1;
                    last = img.into_raw();
                }
            }
            Err(e) => err = e.to_string(),
        }
    }
    step(&format!("capture: {ok}/{frames} frames, {distinct} different, {} ms {err}", t.elapsed().as_millis()));
    drop(cam);
    step("capture: dropped");
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let rounds: usize = a.get(1).and_then(|s| s.parse().ok()).unwrap_or(1);
    let frames: usize = a.get(2).and_then(|s| s.parse().ok()).unwrap_or(20);
    let hold = a.iter().any(|s| s == "hold-com");
    if hold {
        println!("main thread: CoInitializeEx {:#x}", unsafe { CoInitializeEx(std::ptr::null_mut(), 2) });
    }
    let quiet = a.iter().any(|s| s == "quiet");
    let (mut unloaded, t) = (0, Instant::now());
    for r in 1..=rounds {
        QUIET.store(quiet && r > 1, std::sync::atomic::Ordering::Relaxed);
        if !quiet || r % 25 == 1 {
            println!("round {r}, {} ms", t.elapsed().as_millis());
        }
        if r > 1 && loaded().contains("FrameServerClient=-") {
            unloaded += 1;
        }
        let n = thread::spawn(login).join().unwrap();
        if n > 0 && frames > 0 {
            thread::spawn(move || capture(frames)).join().unwrap();
        }
    }
    println!("END: all {rounds} rounds done, no crash; FrameServerClient.dll was unloaded at the start of {unloaded} of them");
}
