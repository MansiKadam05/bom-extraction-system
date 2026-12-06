import { FileUp, UploadCloud } from "lucide-react";
import { useRef, useState } from "react";

interface Props {
  onFile: (file: File) => void;
  onReject: (message: string) => void;
  maxMb?: number;
  disabled?: boolean;
}

export default function UploadZone({ onFile, onReject, maxMb = 50, disabled }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  const accept = (file?: File | null) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") return onReject("Only PDF files are supported.");
    if (file.size === 0) return onReject("The selected file is empty.");
    if (file.size > maxMb * 1024 * 1024) return onReject(`File is larger than ${maxMb} MB.`);
    onFile(file);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (!disabled) accept(e.dataTransfer.files?.[0]);
      }}
      className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-12 text-center transition ${
        over ? "border-safety-500 bg-safety-400/10" : "border-steel-300 bg-white"
      } ${disabled ? "opacity-60" : ""}`}
    >
      <UploadCloud className="mb-3 h-10 w-10 text-steel-400" />
      <p className="text-base font-semibold text-steel-800">Drag &amp; drop a mechanical drawing PDF here</p>
      <p className="mt-1 text-sm text-steel-500">Text-based or scanned, single or multi-page - up to {maxMb} MB</p>
      <button type="button" className="btn btn-dark mt-5" disabled={disabled} onClick={() => input.current?.click()}>
        <FileUp className="h-4 w-4" /> Choose PDF file
      </button>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(e) => {
          accept(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    </div>
  );
}
