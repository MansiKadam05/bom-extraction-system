import { Braces, Check, Copy } from "lucide-react";
import { useMemo, useState } from "react";

export default function JsonPreview({ data }: { data: unknown }) {
  const [copied, setCopied] = useState(false);
  const text = useMemo(() => JSON.stringify(data, null, 2), [data]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable (insecure context) - ignore */
    }
  };
  return (
    <section className="card overflow-hidden">
      <h2 className="card-title justify-between">
        <span className="flex items-center gap-2"><Braces className="h-4 w-4" /> JSON preview</span>
        <button className="btn btn-ghost !px-2.5 !py-1 text-xs normal-case" onClick={copy}>
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />} {copied ? "Copied" : "Copy"}
        </button>
      </h2>
      <pre className="max-h-[420px] overflow-auto bg-steel-900 p-4 font-mono text-xs leading-relaxed text-emerald-200">{text}</pre>
    </section>
  );
}
