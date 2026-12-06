import { Eye } from "lucide-react";
import { useEffect, useState } from "react";

export default function PdfPreview({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);

  return (
    <section className="card overflow-hidden">
      <h2 className="card-title"><Eye className="h-4 w-4" /> PDF preview</h2>
      {url && <iframe title="PDF preview" src={url} className="h-[560px] w-full bg-steel-50" />}
      <p className="border-t border-steel-200 px-4 py-2 text-xs text-steel-500">Rendered locally by your browser's PDF viewer; the file is not shown to anyone else.</p>
    </section>
  );
}
