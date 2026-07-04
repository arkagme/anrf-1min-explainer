import { useState, useEffect, useRef } from "react";
import { startVideoGen } from "../../api/client";

const STEPS = [
  { key: "generate_images",  label: "Generate AI Illustrations" },
  { key: "render_template",  label: "Render Infographic Frame" },
  { key: "synthesize_audio", label: "Synthesise Audio (Sarvam TTS)" },
  { key: "compose_video",    label: "Compose Final Video (FFmpeg)" },
];

export default function VideoTab({ project, onRefresh }) {
  const [status, setStatus]   = useState(project.video_status);
  const [events, setEvents]   = useState([]);
  const [starting, setStarting] = useState(false);
  const esRef = useRef(null);

  const subscribeSSE = () => {
    if (esRef.current) esRef.current.close();
    const es = new EventSource(`/api/projects/${project.id}/status`);
    es.onmessage = e => {
      const data = JSON.parse(e.data);
      if (data.step === "ping") return;
      setEvents(prev => [...prev, data]);
      if (data.step === "done") {
        setStatus("done");
        onRefresh();
        es.close();
      }
      if (data.status === "failed") {
        setStatus("failed");
        es.close();
      }
    };
    esRef.current = es;
  };

  useEffect(() => {
    if (status === "processing") subscribeSSE();
    return () => esRef.current?.close();
  }, []);

  const handleStart = async () => {
    setStarting(true);
    setEvents([]);
    try {
      await startVideoGen(project.id);
      setStatus("processing");
      subscribeSSE();
    } finally {
      setStarting(false);
    }
  };

  const getStepState = (key) => {
    const stepEvents = events.filter(e => e.step === key);
    if (!stepEvents.length) return "pending";
    const last = stepEvents[stepEvents.length - 1];
    if (last.status === "done")   return "done";
    if (last.status === "failed") return "failed";
    return "active";
  };

  const lastMsg = events.length > 0 ? events[events.length - 1].message : "";

  return (
    <div className="p-6 flex flex-col gap-6">
      {status === "none" && (
        <button
          onClick={handleStart}
          disabled={starting || !project.narration}
          className="w-full py-3 rounded-xl bg-blue-600 text-white font-bold text-sm
                     hover:bg-blue-700 disabled:opacity-60"
        >
          {starting ? "Starting pipeline\u2026" : "\uD83C\uDFAC Generate Video"}
        </button>
      )}

      {!project.narration && status === "none" && (
        <p className="text-xs text-center text-orange-600">
          Please generate a script first (Script tab).
        </p>
      )}

      {(status === "processing" || status === "done" || status === "failed") && (
        <div className="flex flex-col gap-3">
          <h3 className="text-xs font-bold text-gray-400 uppercase">Pipeline Progress</h3>
          {STEPS.map(step => {
            const state = getStepState(step.key);
            const msgs = events.filter(e => e.step === step.key);
            return (
              <div key={step.key} className="flex items-start gap-3">
                <div className={`w-6 h-6 rounded-full flex-shrink-0 mt-0.5 flex items-center
                                 justify-center text-xs font-bold
                  ${state === "done"    ? "bg-green-100 text-green-700" :
                    state === "active"  ? "bg-blue-100 text-blue-700 animate-pulse" :
                    state === "failed"  ? "bg-red-100 text-red-700" :
                                         "bg-gray-100 text-gray-400"}`}>
                  {state === "done"   ? "\u2713" :
                   state === "active" ? "\u2026" :
                   state === "failed" ? "\u2717" : "\u25CB"}
                </div>
                <div>
                  <p className={`text-sm font-medium
                    ${state === "done" ? "text-gray-700" : state === "active" ? "text-blue-700" : "text-gray-400"}`}>
                    {step.label}
                  </p>
                  {msgs.length > 0 && (
                    <p className="text-xs text-gray-400 mt-0.5">
                      {msgs[msgs.length - 1].message}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
          {status === "processing" && (
            <p className="text-xs text-blue-600 animate-pulse mt-2">{lastMsg}</p>
          )}
        </div>
      )}

      {status === "done" && (
        <div className="flex flex-col gap-4">
          <div className="bg-black rounded-xl overflow-hidden" style={{ aspectRatio: "9/16", maxHeight: 360 }}>
            <video
              controls
              className="w-full h-full object-contain"
              src={`/api/videos/${project.id}`}
            />
          </div>
          <a
            href={`/api/videos/${project.id}`}
            download={`anrf-arg-${project.file_num}.mp4`}
            className="w-full py-2.5 rounded-lg bg-green-600 text-white text-sm font-semibold
                       text-center hover:bg-green-700 block"
          >
            ⬇ Download MP4
          </a>
          <button
            onClick={handleStart}
            className="w-full py-2 rounded-lg border border-gray-300 text-gray-600 text-sm
                       font-semibold hover:bg-gray-50"
          >
            ↺ Regenerate
          </button>
        </div>
      )}

      {status === "failed" && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-sm text-red-700">
          <p className="font-bold mb-1">Generation failed</p>
          <p>{project.video_error || "Unknown error. Check backend logs."}</p>
          <button onClick={handleStart} className="mt-3 text-red-600 underline text-xs">
            Try again
          </button>
        </div>
      )}
    </div>
  );
}
