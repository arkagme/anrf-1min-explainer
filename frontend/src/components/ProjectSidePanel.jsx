import { useState, useEffect } from "react";
import { X } from "lucide-react";
import OverviewTab from "./tabs/OverviewTab";
import ScriptTab from "./tabs/ScriptTab";
import VideoTab from "./tabs/VideoTab";
import { getProject } from "../api/client";

const TABS = ["Overview", "Script", "Video"];

export default function ProjectSidePanel({ projectId, onClose }) {
  const [tab, setTab] = useState("Overview");
  const [project, setProject] = useState(null);

  const refresh = () => getProject(projectId).then(setProject);

  useEffect(() => { refresh(); }, [projectId]);

  if (!project) {
    return (
      <div className="fixed inset-0 z-50 flex justify-end">
        <div className="w-full max-w-xl h-full bg-white shadow-2xl flex items-center justify-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600" />
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex">
      <div className="flex-1 bg-black/40" onClick={onClose} />
      <div className="w-full max-w-xl h-full bg-white shadow-2xl flex flex-col overflow-hidden">
        <div className="px-6 py-4 border-b flex items-start gap-3">
          <div className="flex-1">
            <p className="text-xs text-gray-400 mb-1">{project.file_num}</p>
            <h2 className="font-bold text-gray-900 text-sm leading-snug line-clamp-2">
              {project.title}
            </h2>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-700 mt-1">
            <X size={20} />
          </button>
        </div>
        <div className="flex border-b px-6">
          {TABS.map(t => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-3 text-sm font-semibold border-b-2 transition-colors
                ${tab === t
                  ? "border-blue-600 text-blue-700"
                  : "border-transparent text-gray-500 hover:text-gray-700"}`}
            >
              {t}
            </button>
          ))}
        </div>
        <div className="flex-1 overflow-y-auto">
          {tab === "Overview" && <OverviewTab project={project} onRefresh={refresh} onSwitchTab={setTab} />}
          {tab === "Script" && <ScriptTab project={project} onRefresh={refresh} onSwitchTab={setTab} />}
          {tab === "Video" && <VideoTab project={project} onRefresh={refresh} />}
        </div>
      </div>
    </div>
  );
}
