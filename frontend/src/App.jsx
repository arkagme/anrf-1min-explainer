import { useState, useEffect } from "react";
import Header from "./components/Header";
import FilterBar from "./components/FilterBar";
import ProjectGrid from "./components/ProjectGrid";
import ProjectSidePanel from "./components/ProjectSidePanel";
import { fetchProjects } from "./api/client";

export default function App() {
  const [projects, setProjects] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [subArea, setSubArea] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState(null);
  const LIMIT = 30;

  useEffect(() => {
    setLoading(true);
    fetchProjects({ search, subArea, offset, limit: LIMIT })
      .then(d => { setProjects(d.projects); setTotal(d.total); })
      .finally(() => setLoading(false));
  }, [search, subArea, offset]);

  return (
    <div className="min-h-screen bg-gray-50">
      <Header />
      <div className="max-w-screen-xl mx-auto px-4 py-6">
        <FilterBar
          search={search} onSearch={setSearch}
          subArea={subArea} onSubArea={setSubArea}
        />
        <p className="text-sm text-gray-500 mb-4">{total} projects</p>
        <ProjectGrid
          projects={projects}
          loading={loading}
          onSelect={setSelected}
        />
        <div className="flex justify-center gap-4 mt-8">
          <button disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - LIMIT))}
            className="px-4 py-2 rounded-lg bg-white border disabled:opacity-40"
          >&larr; Prev</button>
          <span className="py-2 text-gray-600">
            {Math.floor(offset / LIMIT) + 1} / {Math.ceil(total / LIMIT)}
          </span>
          <button disabled={offset + LIMIT >= total}
            onClick={() => setOffset(offset + LIMIT)}
            className="px-4 py-2 rounded-lg bg-white border disabled:opacity-40"
          >Next &rarr;</button>
        </div>
      </div>
      {selected && (
        <ProjectSidePanel
          projectId={selected}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
