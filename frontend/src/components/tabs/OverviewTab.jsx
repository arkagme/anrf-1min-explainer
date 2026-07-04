import { useState } from "react";
import { fetchDetails } from "../../api/client";

function formatRupees(amount) {
  if (!amount) return "\u2014";
  const n = Number(amount);
  if (n >= 10000000) return `\u20B9${(n / 10000000).toFixed(2)} Cr`;
  if (n >= 100000)   return `\u20B9${(n / 100000).toFixed(2)} L`;
  return `\u20B9${n.toLocaleString("en-IN")}`;
}

function Field({ label, value, mono }) {
  return (
    <div>
      <p className="text-xs text-gray-400">{label}</p>
      <p className={`text-sm text-gray-800 font-medium ${mono ? "font-mono" : ""}`}>
        {value || "\u2014"}
      </p>
    </div>
  );
}

export default function OverviewTab({ project, onRefresh, onSwitchTab }) {
  const [loading, setLoading] = useState(false);

  const handleFetch = async () => {
    setLoading(true);
    try {
      await fetchDetails(project.id);
      await onRefresh();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-6 flex flex-col gap-5">
      <div>
        <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">PI Details</h3>
        <div className="grid grid-cols-2 gap-2 text-sm">
          <Field label="Name" value={project.pi_name} />
          <Field label="Designation" value={project.pi_designation} />
          <Field label="Department" value={project.pi_department} />
          <Field label="Email" value={project.pi_email} mono />
        </div>
      </div>
      <div>
        <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">Institute</h3>
        <p className="text-sm font-semibold text-gray-800">{project.institute}</p>
        {project.institute_addr && (
          <p className="text-xs text-gray-500 mt-1">{project.institute_addr}</p>
        )}
      </div>
      <div>
        <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">Grant Details</h3>
        <div className="grid grid-cols-2 gap-2 text-sm">
          <Field label="File #" value={project.file_num} />
          <Field label="Sanction Date" value={project.sanction_date} />
          <Field label="Total Cost" value={formatRupees(project.total_cost)} />
          <Field label="Domain" value={project.sub_area} />
        </div>
      </div>
      {project.rationale || project.scraped_at ? (
        <div>
          <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">Project Summary</h3>
          {project.rationale ? (
            <p className="text-sm text-gray-700 leading-relaxed whitespace-pre-wrap">
              {project.rationale}
            </p>
          ) : (
            <p className="text-sm text-gray-400 italic mb-3">
              Project was scraped but the full rationale could not be extracted.
              PI details below were saved correctly. You can still generate a script
              using the available project information.
            </p>
          )}
          <button
            onClick={() => onSwitchTab("Script")}
            className="mt-4 w-full py-2.5 rounded-lg bg-blue-600 text-white text-sm font-semibold hover:bg-blue-700"
          >
            {project.has_script || project.narration ? "Edit Script \u2192" : "Generate Script \u2192"}
          </button>
        </div>
      ) : (
        <div>
          <p className="text-sm text-gray-500 mb-3">
            Project details haven't been loaded from the PRISM portal yet.
          </p>
          <button
            onClick={handleFetch}
            disabled={loading}
            className="w-full py-2.5 rounded-lg border-2 border-blue-600 text-blue-700 text-sm
                       font-semibold hover:bg-blue-50 disabled:opacity-60"
          >
            {loading ? "Fetching\u2026" : "Fetch Full Details from PRISM \u2193"}
          </button>
        </div>
      )}
    </div>
  );
}
