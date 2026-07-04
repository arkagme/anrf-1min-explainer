export default function FilterBar({ search, onSearch, subArea, onSubArea }) {
  return (
    <div className="flex gap-4 mb-4">
      <input
        type="text"
        placeholder="Search projects, PI, or institute..."
        value={search}
        onChange={e => onSearch(e.target.value)}
        className="flex-1 rounded-lg border border-gray-200 px-4 py-2 text-sm
                   focus:outline-none focus:ring-2 focus:ring-blue-500"
      />
      <select
        value={subArea}
        onChange={e => onSubArea(e.target.value)}
        className="rounded-lg border border-gray-200 px-4 py-2 text-sm
                   focus:outline-none focus:ring-2 focus:ring-blue-500"
      >
        <option value="">All domains</option>
        <option value="Computer Science">Computer Science</option>
        <option value="Biological">Biological Sciences</option>
        <option value="Biomedical">Biomedical &amp; Health</option>
        <option value="Chemistry">Chemistry</option>
        <option value="Physics">Physics</option>
        <option value="Mechanical">Mechanical &amp; Robotics</option>
        <option value="Earth">Earth &amp; Atmospheric</option>
        <option value="Power">Power &amp; Electric Vehicle</option>
        <option value="Communication">Communication &amp; Signal</option>
        <option value="Material">Material &amp; Mining</option>
        <option value="Chemical">Chemical Engineering</option>
        <option value="Mathematics">Mathematical Sciences</option>
      </select>
    </div>
  );
}
