import { FileText } from "lucide-react";
import { formatBytes } from "../utils/bom";

export default function FileInfo({ file }: { file: File }) {
  return (
    <div className="flex items-center gap-3">
      <div className="rounded-md bg-steel-100 p-2.5 text-steel-600">
        <FileText className="h-6 w-6" />
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold text-steel-900" title={file.name}>{file.name}</p>
        <p className="text-xs text-steel-500">
          {formatBytes(file.size)} - PDF - modified {new Date(file.lastModified).toLocaleDateString()}
        </p>
      </div>
    </div>
  );
}
