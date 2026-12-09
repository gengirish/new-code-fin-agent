"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Loader2, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { deleteDocument, listDocuments, uploadDocument } from "@/lib/api";
import type { ResearchDocument } from "@/lib/types";
import { cn } from "@/lib/utils";

const ACCEPT = ".pdf,.docx,.txt,.md,.markdown";

const STATUS_STYLES: Record<ResearchDocument["status"], string> = {
  pending: "bg-muted text-muted-foreground",
  processing: "bg-accent/10 text-accent",
  ready: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  failed: "bg-destructive/10 text-destructive",
};

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function DocumentRow({ doc }: { doc: ResearchDocument }) {
  const queryClient = useQueryClient();
  const removeMutation = useMutation({
    mutationFn: () => deleteDocument(doc.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });

  return (
    <li
      data-testid="document-row"
      className="flex items-center justify-between gap-4 px-5 py-3 transition-colors hover:bg-surface-raised/40"
    >
      <div className="flex min-w-0 items-start gap-3">
        <FileText className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
        <div className="min-w-0">
          <p className="truncate font-medium text-foreground">{doc.filename}</p>
          <p className="text-xs text-muted-foreground">
            {formatSize(doc.size_bytes)}
            {doc.page_count ? ` · ${doc.page_count} page${doc.page_count === 1 ? "" : "s"}` : ""}
            {doc.chunk_count ? ` · ${doc.chunk_count} citable passages` : ""}
            {` · ${new Date(doc.created_at).toLocaleDateString()}`}
          </p>
          {doc.tickers.length > 0 && (
            <p className="mt-1 font-mono text-xs text-muted-foreground">{doc.tickers.join(" ")}</p>
          )}
          {doc.status === "failed" && doc.error_message && (
            <p className="mt-1 text-xs text-destructive">{doc.error_message}</p>
          )}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-3">
        <span
          data-testid="document-status"
          className={cn(
            "rounded-full px-2 py-0.5 text-[11px] font-medium capitalize",
            STATUS_STYLES[doc.status],
          )}
        >
          {doc.status}
        </span>
        <button
          type="button"
          aria-label={`Delete ${doc.filename}`}
          disabled={removeMutation.isPending}
          onClick={() => removeMutation.mutate()}
          className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive"
        >
          {removeMutation.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Trash2 className="h-4 w-4" />
          )}
        </button>
      </div>
    </li>
  );
}

export default function DocumentsPage() {
  const queryClient = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [tickers, setTickers] = useState("");

  const documentsQuery = useQuery({
    queryKey: ["documents"],
    queryFn: listDocuments,
    // Extraction runs in the worker; poll until nothing is still in flight.
    refetchInterval: (query) =>
      query.state.data?.some((d) => d.status === "pending" || d.status === "processing")
        ? 3000
        : false,
  });

  const uploadMutation = useMutation({
    mutationFn: (file: File) => uploadDocument(file, { tickers }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      if (fileInput.current) fileInput.current.value = "";
    },
  });

  const documents = documentsQuery.data ?? [];

  return (
    <div>
      <PageHeader
        eyebrow="Provenance"
        title="Research documents"
        description="Upload broker research, expert-call notes and internal memos. Analysts cite them by page and paragraph; shared reports show the citation but never the document text."
      />

      <div className="space-y-6 animate-in animate-in-delay-1">
        <Panel>
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              const file = fileInput.current?.files?.[0];
              if (file) uploadMutation.mutate(file);
            }}
          >
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground">File (PDF, DOCX, TXT, MD)</span>
              <input
                ref={fileInput}
                type="file"
                accept={ACCEPT}
                data-testid="document-file-input"
                className="text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-accent/10 file:px-3 file:py-2 file:text-sm file:font-medium file:text-accent"
              />
            </label>
            <label className="flex flex-1 flex-col gap-1 text-sm">
              <span className="text-muted-foreground">Tickers covered (comma-separated)</span>
              <input
                type="text"
                data-testid="document-tickers-input"
                value={tickers}
                onChange={(e) => setTickers(e.target.value.toUpperCase())}
                placeholder="AAPL, MSFT"
                className="rounded-lg border border-border/60 bg-background px-3 py-2 font-mono text-sm uppercase outline-none ring-accent focus:ring-1"
              />
            </label>
            <Button type="submit" disabled={uploadMutation.isPending}>
              {uploadMutation.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <>
                  <Upload className="h-4 w-4" />
                  Upload
                </>
              )}
            </Button>
          </form>
          <p className="mt-3 text-xs text-muted-foreground">
            Only documents tagged with a ticker are used when that ticker is analysed. Uploaded
            text is never redistributed in shared reports or PDFs.
          </p>
          {uploadMutation.isError && (
            <p className="mt-2 text-sm text-destructive" role="alert">
              {uploadMutation.error instanceof Error
                ? uploadMutation.error.message
                : "Upload failed"}
            </p>
          )}
          {uploadMutation.isSuccess && uploadMutation.data.duplicate && (
            <p className="mt-2 text-sm text-muted-foreground">
              This file is already in your library.
            </p>
          )}
        </Panel>

        <Panel padding={false} className="overflow-hidden">
          <ul className="divide-y divide-border/40" data-testid="document-list">
            {documentsQuery.isLoading ? (
              <li className="px-5 py-10 text-center text-sm text-muted-foreground">
                Loading documents…
              </li>
            ) : documents.length === 0 ? (
              <li className="px-5 py-10 text-center text-sm text-muted-foreground">
                No documents yet — upload research to cite it in a thesis.
              </li>
            ) : (
              documents.map((doc) => <DocumentRow key={doc.id} doc={doc} />)
            )}
          </ul>
        </Panel>
      </div>
    </div>
  );
}
