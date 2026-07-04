const DOMAIN_COLORS = {
  "computer": "#1E40AF", "biological": "#059669", "biomedical": "#0284C7",
  "health": "#0284C7", "mechanical": "#7C3AED", "chemistry": "#7C2D12",
  "chemical": "#7C2D12", "physics": "#B45309", "earth": "#065F46",
  "power": "#D97706", "communication": "#0369A1", "material": "#4338CA",
};

function getDomainColor(subArea) {
  const lower = (subArea || "").toLowerCase();
  for (const [key, color] of Object.entries(DOMAIN_COLORS)) {
    if (lower.includes(key)) return color;
  }
  return "#6B7280";
}

function formatRupees(amount) {
  if (!amount) return "\u2014";
  const n = Number(amount);
  if (n >= 10000000) return `\u20B9${(n / 10000000).toFixed(2)} Cr`;
  if (n >= 100000)   return `\u20B9${(n / 100000).toFixed(2)} L`;
  return `\u20B9${n.toLocaleString("en-IN")}`;
}

export default function ProjectCard({ project, onSelect }) {
  const borderColor = getDomainColor(project.sub_area || "");
  const status = project.video_status || "none";

  return (
    <div
      className="bg-white rounded-xl shadow-sm border border-gray-100 p-5 flex flex-col gap-3
                 hover:shadow-md transition-shadow cursor-pointer"
      style={{ borderLeft: `4px solid ${borderColor}` }}
      onClick={() => onSelect(project.id)}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold px-2 py-1 rounded-full bg-gray-100 text-gray-600 truncate max-w-[70%]">
          {project.sub_area}
        </span>
        {status === "done" && (
          <span className="text-xs font-semibold px-2 py-1 rounded-full bg-green-100 text-green-700">
            ✓ Video
          </span>
        )}
        {status === "processing" && (
          <span className="text-xs font-semibold px-2 py-1 rounded-full bg-yellow-100 text-yellow-700 animate-pulse">
            ⏳ Generating
          </span>
        )}
      </div>
      <h3 className="font-bold text-gray-900 text-sm leading-snug line-clamp-3">
        {project.title}
      </h3>
      <div className="flex flex-col gap-1 text-xs text-gray-500">
        <span>👤 {project.pi_name}</span>
        <span className="truncate">🏛 {project.institute}</span>
        <span>💰 {formatRupees(project.total_cost)}
              {project.sanction_date && ` · ${project.sanction_date}`}</span>
      </div>
      <button
        className="mt-auto w-full py-2 rounded-lg text-sm font-semibold text-white
                   transition-colors"
        style={{ backgroundColor: borderColor }}
        onClick={e => { e.stopPropagation(); onSelect(project.id); }}
      >
        {status === "done" ? "▶ Watch Video" : "Generate Video →"}
      </button>
    </div>
  );
}
