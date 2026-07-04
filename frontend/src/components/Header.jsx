export default function Header() {
  return (
    <header className="bg-white border-b border-gray-200">
      <div className="max-w-screen-xl mx-auto px-4 py-4 flex items-center gap-4">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 bg-gradient-to-br from-blue-700 to-blue-500"
               style={{ clipPath: "polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%)" }} />
          <div>
            <p className="text-xl font-black text-blue-900 leading-tight tracking-wide">ANRF</p>
            <p className="text-xs font-bold text-blue-500 tracking-wider">ARG PROJECT</p>
          </div>
        </div>
        <div className="w-px h-10 bg-gray-300" />
        <h1 className="text-lg font-bold text-gray-700">Research-to-Reel Explainer</h1>
      </div>
    </header>
  );
}
