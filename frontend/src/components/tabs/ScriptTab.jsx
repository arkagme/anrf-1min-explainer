import { useState } from "react";
import { generateScript, saveScript } from "../../api/client";

function Section({ label, color, headline, detail, onChange }) {
  const [open, setOpen] = useState(true);
  return (
    <div className="border rounded-lg overflow-hidden">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center gap-3 px-4 py-3 text-left transition-all"
        style={{ background: color }}
      >
        <span className="font-black text-white text-lg">{label}</span>
        <span className="text-white/70 ml-auto">{open ? "\u25B2" : "\u25BC"}</span>
      </button>
      {open && (
        <div className="p-4 flex flex-col gap-3 bg-gray-50">
          <div>
            <label className="text-xs text-gray-500 mb-1 block">Headline</label>
            <input
              type="text"
              value={headline}
              onChange={e => onChange("headline", e.target.value)}
              className="w-full rounded border border-gray-200 px-3 py-2 text-sm font-semibold
                         focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="text-xs text-gray-500 mb-1 block">Detail</label>
            <textarea
              rows={3}
              value={detail}
              onChange={e => onChange("detail", e.target.value)}
              className="w-full rounded border border-gray-200 px-3 py-2 text-sm
                         focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
            />
          </div>
        </div>
      )}
    </div>
  );
}

export default function ScriptTab({ project, onRefresh, onSwitchTab }) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [script, setScript] = useState({
    why_headline:          project.why_headline          || "",
    why_detail:            project.why_detail            || "",
    why_highlight_words:   project.why_highlight_words   || [],
    how_headline:          project.how_headline          || "",
    how_detail:            project.how_detail            || "",
    how_highlight_words:   project.how_highlight_words   || [],
    impact_headline:       project.impact_headline       || "",
    impact_detail:         project.impact_detail         || "",
    impact_highlight_words: project.impact_highlight_words || [],
    narration:             project.narration             || "",
  });

  const wordCount = script.narration.trim().split(/\s+/).filter(Boolean).length;

  const handleGenerate = async () => {
    setLoading(true);
    try {
      const result = await generateScript(project.id);
      setScript({
        why_headline:          result.why_headline          || "",
        why_detail:            result.why_detail            || "",
        why_highlight_words:   result.why_highlight_words   || [],
        how_headline:          result.how_headline          || "",
        how_detail:            result.how_detail            || "",
        how_highlight_words:   result.how_highlight_words   || [],
        impact_headline:       result.impact_headline       || "",
        impact_detail:         result.impact_detail         || "",
        impact_highlight_words: result.impact_highlight_words || [],
        narration:             result.narration             || "",
      });
      await onRefresh();
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await saveScript(project.id, {
        why_headline:          script.why_headline,
        why_detail:            script.why_detail,
        why_highlight_words:   script.why_highlight_words   || [],
        how_headline:          script.how_headline,
        how_detail:            script.how_detail,
        how_highlight_words:   script.how_highlight_words   || [],
        impact_headline:       script.impact_headline,
        impact_detail:         script.impact_detail,
        impact_highlight_words: script.impact_highlight_words || [],
        narration:             script.narration,
      });
      await onRefresh();
    } finally {
      setSaving(false);
    }
  };

  if (!project.rationale && !project.scraped_at) {
    return (
      <div className="p-6 text-center text-sm text-gray-500">
        Please fetch project details first (Overview tab).
      </div>
    );
  }

  return (
    <div className="p-6 flex flex-col gap-5">
      <button
        onClick={handleGenerate}
        disabled={loading}
        className="w-full py-2.5 rounded-lg bg-indigo-600 text-white text-sm font-semibold
                   hover:bg-indigo-700 disabled:opacity-60"
      >
        {loading ? "Generating with Gemini\u2026" : "\u2728 Generate Script with AI"}
      </button>

      <Section label="WHY" color="#003FA7"
        headline={script.why_headline} detail={script.why_detail}
        onChange={(field, val) => setScript(s => ({ ...s, [`why_${field}`]: val }))}
      />
      <Section label="HOW" color="#01708F"
        headline={script.how_headline} detail={script.how_detail}
        onChange={(field, val) => setScript(s => ({ ...s, [`how_${field}`]: val }))}
      />
      <Section label="IMPACT" color="#4B3EAC"
        headline={script.impact_headline} detail={script.impact_detail}
        onChange={(field, val) => setScript(s => ({ ...s, [`impact_${field}`]: val }))}
      />

      <div>
        <div className="flex items-center justify-between mb-2">
          <label className="text-xs font-bold text-gray-600 uppercase">Narration (TTS Script)</label>
          <span className={`text-xs font-mono ${wordCount > 155 ? "text-red-500" : "text-gray-400"}`}>
            {wordCount} words (~{Math.round(wordCount / 2.4)}s)
          </span>
        </div>
        <textarea
          rows={10}
          value={script.narration}
          onChange={e => setScript(s => ({ ...s, narration: e.target.value }))}
          className="w-full rounded-lg border border-gray-200 p-3 text-sm text-gray-700
                     focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
          placeholder="The full narration script for the video\u2026"
        />
        <p className="text-xs text-gray-400 mt-1">Target: 140-155 words for a ~60-second video</p>
      </div>

      <div className="flex gap-3">
        <button
          onClick={handleSave}
          disabled={saving}
          className="flex-1 py-2.5 rounded-lg border-2 border-gray-300 text-gray-700 text-sm
                     font-semibold hover:border-gray-400 disabled:opacity-60"
        >
          {saving ? "Saving\u2026" : "Save Changes"}
        </button>
        <button
          onClick={() => { handleSave().then(() => onSwitchTab("Video")); }}
          disabled={!script.narration || saving}
          className="flex-1 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-semibold
                     hover:bg-blue-700 disabled:opacity-60"
        >
          Generate Video \u2192
        </button>
      </div>
    </div>
  );
}
