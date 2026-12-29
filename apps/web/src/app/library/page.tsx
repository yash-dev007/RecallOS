"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Brain, Loader2, Search, Trash2, Upload } from "lucide-react";
import { ApiError, api, apiFetch, type Book, type UserProfile } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Dictation } from "@/components/Dictation";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input, LoadingSpinner, Select } from "@/components/ui";
import { isSupportedLanguage, LANGUAGES } from "@/lib/format";

const STATUS_TONE: Record<string, "sage" | "amber" | "red" | "forest"> = {
  ready: "sage",
  processing: "amber",
  indexing: "amber",
  ocr_required: "amber",
  uploaded: "amber",
  failed: "red",
};

interface UploadLimits {
  max_upload_mb: number;
  max_pdf_pages: number;
  direct_upload_threshold_mb: number;
  direct_upload_enabled: boolean;
}

const DEFAULT_LIMITS: UploadLimits = {
  max_upload_mb: 100,
  max_pdf_pages: 1500,
  direct_upload_threshold_mb: 4,
  direct_upload_enabled: true,
};

function LibrarySkeleton() {
  return (
    <div aria-hidden="true" className="book-grid mt-4 grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <div key={i} className="study-card flex flex-col">
          <div className="flex items-center gap-4">
            <div className="skeleton h-[88px] w-16 shrink-0 rounded-l-sm rounded-r-lg" />
            <div className="min-w-0 flex-1">
              <div className="skeleton h-5 w-4/5 rounded-lg" />
              <div className="skeleton mt-2 h-4 w-3/5 rounded-full" />
              <div className="skeleton mt-2 h-5 w-16 rounded-full" />
            </div>
          </div>
          <div className="mt-auto flex items-center gap-2 pt-5">
            <div className="skeleton h-9 w-20 rounded-full" />
            <div className="skeleton h-9 w-32 rounded-full" />
            <div className="skeleton ml-auto h-8 w-8 rounded-lg" />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function LibraryPage() {
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebouncedQ(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<UserProfile>("/api/v1/me") });
  const saved = me.data?.preferences.book_language;
  const bookLanguage = saved && isSupportedLanguage(saved) ? saved : "en-IN";
  const [pdfOverride, setLanguage] = useState<string>();
  const language = pdfOverride ?? bookLanguage;
  const limitsQuery = useQuery<UploadLimits>({
    queryKey: ["upload-limits"],
    queryFn: () => api.get<UploadLimits>("/api/v1/upload-limits"),
    staleTime: 5 * 60_000,
  });
  const limits = limitsQuery.data ?? DEFAULT_LIMITS;
  // Until /upload-limits answers, only the server can enforce the real limits.
  const limitsKnown = Boolean(limitsQuery.data);
  const effectiveLimitMb = limits.direct_upload_enabled
    ? limits.max_upload_mb
    : Math.min(limits.max_upload_mb, limits.direct_upload_threshold_mb);

  const books = useQuery<Book[]>({
    queryKey: debouncedQ ? ["books", debouncedQ] : ["books"],
    queryFn: ({ signal }) =>
      api.get<Book[]>(`/api/v1/books${debouncedQ ? `?q=${encodeURIComponent(debouncedQ)}` : ""}`, signal),
    placeholderData: keepPreviousData,
  });

  // Poll while a book is processing, with backoff and a cap so a wedged job
  // doesn't hammer the full list every 3s for the life of the page.
  const pollAttempts = useRef(0);
  useEffect(() => {
    const processing = (books.data ?? []).some((b) =>
      ["uploaded", "processing", "indexing"].includes(b.status),
    );
    if (!processing) {
      pollAttempts.current = 0;
      return;
    }
    if (pollAttempts.current >= 20) return;
    const delay = Math.min(3000 * 1.5 ** pollAttempts.current, 15000);
    const t = setTimeout(() => {
      pollAttempts.current++;
      void queryClient.invalidateQueries({ queryKey: ["books"] });
    }, delay);
    return () => clearTimeout(t);
  }, [books.data, queryClient]);

  async function onUpload(file: File | undefined) {
    if (!file) return;
    setError(null);
    if (limitsKnown && file.size > effectiveLimitMb * 1024 * 1024) {
      setError(`This PDF is ${(file.size / (1024 * 1024)).toFixed(1)} MB — the upload limit is ${effectiveLimitMb} MB.`);
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
    const directThreshold = limits.direct_upload_threshold_mb * 1_000_000;
    if (limitsKnown && file.size > directThreshold && !limits.direct_upload_enabled) {
      setError(`Files over ${limits.direct_upload_threshold_mb} MB need direct cloud upload, which isn't configured on this deployment.`);
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
    setUploading(true);
    try {
      // Hosting functions reject bodies over ~4.5 MB (413); larger PDFs go
      // straight to object storage via a presigned URL, then register here.
      if (file.size > directThreshold) {
        const { url, key } = await api.post<{ url: string; key: string }>("/api/v1/books/upload-url", {
          filename: file.name,
        });
        const put = await fetch(url, {
          method: "PUT",
          body: file,
          headers: { "Content-Type": file.type || "application/pdf" },
        });
        if (!put.ok) throw new Error(`Direct upload failed (${put.status}). Please try again.`);
        await api.post<Book>("/api/v1/books/upload-complete", { key, filename: file.name, language });
      } else {
        const form = new FormData();
        form.append("file", file);
        await apiFetch<Book>(`/api/v1/books/upload?language=${encodeURIComponent(language)}`, { method: "POST", body: form });
      }
      await queryClient.invalidateQueries({ queryKey: ["books"] });
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 413
          ? `This PDF exceeds the ${effectiveLimitMb} MB upload limit.`
          : e instanceof Error
            ? e.message
            : "Upload failed",
      );
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const retry = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/books/${id}/retry`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["books"] }),
    onError: (e) => setError(e instanceof Error ? e.message : "Retry failed"),
  });

  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/books/${id}`),
    // Optimistic removal: the card disappears immediately; restored on error.
    onMutate: async (id: string) => {
      await queryClient.cancelQueries({ queryKey: ["books"] });
      const previous = queryClient.getQueriesData<Book[]>({ queryKey: ["books"] });
      queryClient.setQueriesData<Book[]>({ queryKey: ["books"] }, (old) =>
        old?.filter((b) => b.id !== id),
      );
      return { previous };
    },
    onError: (_error, _id, context) => {
      for (const [key, data] of context?.previous ?? []) queryClient.setQueryData(key, data);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["books"] }),
  });

  return (
    <Shell>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>My <em>library</em></h1>
          <p className="mt-1 max-w-lg text-sm text-charcoal/70">
            In live mode, Sarvam Vision reads every page of your PDF. Only upload documents you have permission to share.
          </p>
          <p className="mt-1.5 max-w-lg text-xs text-charcoal/60">
            PDF only · up to {effectiveLimitMb} MB · up to {limits.max_pdf_pages.toLocaleString()} pages
            {limits.direct_upload_enabled && (
              <> · files over {limits.direct_upload_threshold_mb} MB upload directly to secure storage</>
            )}
          </p>
        </div>
        <div className="flex w-full flex-wrap items-end gap-2 sm:w-auto">
          <Select label="PDF language" value={language} disabled={uploading}
            onChange={(event) => setLanguage(event.target.value)}>
            {LANGUAGES.map(({ code, label }) => <option key={code} value={code}>{label}</option>)}
          </Select>
          <input
            ref={fileRef}
            type="file"
            accept="application/pdf,.pdf"
            className="hidden"
            aria-label="Choose PDF"
            onChange={(e) => onUpload(e.target.files?.[0])}
          />
          <Button onClick={() => fileRef.current?.click()} disabled={uploading}>
            {uploading ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Upload size={16} aria-hidden />}
            {uploading ? "Uploading…" : "Upload PDF"}
          </Button>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <h2>Books &amp; notes</h2>
        <label className="relative block w-full sm:w-72">
          <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-charcoal/40" aria-hidden />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Search title or author" placeholder="Search title or author…"
            className="w-full rounded-lg border border-charcoal/15 bg-white py-2 pl-9 pr-3 text-sm focus:border-forest focus:outline-none"
          />
        </label>
      </div>

      {error && (
        <div className="mt-4">
          <ErrorBanner message={error} />
        </div>
      )}

      <div className="mt-6">
        {books.isLoading ? (
          <div>
            <LoadingSpinner label="Loading your library…" />
            <LibrarySkeleton />
          </div>
        ) : books.isError ? (
          <ErrorBanner message="Could not load your library. Refresh the page to try again." />
        ) : books.data && books.data.length > 0 ? (
          <div className="book-grid grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {books.data.map((book) => (
              <Card key={book.id} className="flex flex-col">
                <div className="flex items-center gap-4">
                  <span className="book-spine" aria-hidden>{book.title.slice(0, 1)}</span>
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-2 text-lg font-semibold" title={book.title}>{book.title}</p>
                    <p className="truncate text-sm text-charcoal/60">
                      {book.author || "Unknown author"}
                      {book.page_count ? ` · ${book.page_count} page${book.page_count === 1 ? "" : "s"}` : ""}
                    </p>
                    <Badge tone={STATUS_TONE[book.status] ?? "amber"}>{book.status.replace("_", " ")}</Badge>
                  </div>
                </div>
                {book.status === "failed" && book.error_message && (
                  <p className="mt-2 text-sm text-red-700">{book.error_message}</p>
                )}
                {book.status === "ocr_required" && (
                  <p className="mt-2 text-sm text-amber-warn">
                    Some pages look scanned. Text extraction may be partial until OCR runs.
                  </p>
                )}
                <div className="mt-auto flex flex-wrap items-center gap-2 pt-5">
                  {book.status === "ready" ? (
                    <>
                      <Link
                        href={`/reader/${book.id}`}
                        className="inline-flex items-center gap-2 rounded-lg bg-forest px-3 py-1.5 text-sm font-medium text-white hover:bg-forest-deep"
                      >
                        <BookOpen size={15} aria-hidden /> Read
                      </Link>
                      <Link
                        href={`/learn?bookId=${book.id}`}
                        className="inline-flex items-center gap-2 rounded-lg bg-sage px-3 py-1.5 text-sm font-medium text-forest-deep hover:bg-sage/70"
                      >
                        <Brain size={15} aria-hidden /> Brain Test
                      </Link>
                    </>
                  ) : (
                    <>
                      <span
                        aria-disabled="true"
                        title={book.status === "failed" ? "This book failed to process" : "Still processing — Read and Brain Test unlock when it's ready"}
                        className="inline-flex cursor-not-allowed items-center gap-2 rounded-lg bg-sage px-3 py-1.5 text-sm font-medium text-charcoal/40"
                      >
                        <BookOpen size={15} aria-hidden /> Read
                      </span>
                      <span
                        aria-disabled="true"
                        title={book.status === "failed" ? "This book failed to process" : "Still processing — Read and Brain Test unlock when it's ready"}
                        className="inline-flex cursor-not-allowed items-center gap-2 rounded-lg bg-sage px-3 py-1.5 text-sm font-medium text-charcoal/40"
                      >
                        <Brain size={15} aria-hidden /> Brain Test
                      </span>
                    </>
                  )}
                  {(book.status === "failed" || book.status === "ocr_required") && (
                    <Button variant="secondary" onClick={() => retry.mutate(book.id)} disabled={retry.isPending}>
                      Retry
                    </Button>
                  )}
                  <button
                    aria-label={`Delete ${book.title}`}
                    disabled={remove.isPending}
                    aria-busy={remove.isPending && remove.variables === book.id}
                    onClick={() => {
                      if (window.confirm(`Delete "${book.title}" and all its notes and revisions?`)) {
                        remove.mutate(book.id);
                      }
                    }}
                    className="ml-auto rounded-lg p-2 text-charcoal/50 hover:bg-red-50 hover:text-red-700"
                  >
                    {remove.isPending && remove.variables === book.id
                      ? <Loader2 size={16} className="animate-spin" aria-hidden />
                      : <Trash2 size={16} aria-hidden />}
                  </button>
                </div>
                {remove.isError && remove.variables === book.id && (
                  <ErrorBanner message="Couldn’t confirm deletion. Refresh your library before trying again." />
                )}
              </Card>
            ))}
          </div>
        ) : (
          <EmptyState title={q ? "No matching books" : "Your library is empty"}>
            {q ? "Try another title or author." : "Upload a PDF or paste your notes below to start reading."}
          </EmptyState>
        )}
      </div>

      <div className="mt-8">
        <ManualBookHint language={bookLanguage} />
      </div>
    </Shell>
  );
}

function ManualBookHint({ language }: { language: string }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.post<Book>("/api/v1/books", { title: title || "Untitled notes", text, language }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["books"] });
      setOpen(false);
      setText("");
      setTitle("");
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Could not create"),
  });

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>Type or dictate notes</h2>
          <p className="text-sm text-charcoal/60">No PDF handy? Turn notes or an article into a readable book.</p>
        </div>
        <Button variant="secondary" onClick={() => setOpen((v) => !v)}>
          {open ? "Close" : "Add text"}
        </Button>
      </div>
      {open && (
        <form
          className="mt-4 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <Input label="Title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="My study notes" />
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-charcoal/80">Text</span>
            <textarea
              required
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={6}
              className="w-full rounded-lg border border-charcoal/15 bg-white px-3 py-2 text-sm focus:border-forest focus:outline-none"
              placeholder="Paste a chapter, article or your class notes…"
            />
          </label>
          <Dictation setNote={setText} disabled={create.isPending} />
          <p className="text-xs text-charcoal/70">Live mode sends recordings to Sarvam for dictation and saved passages for search indexing.</p>
          {error && <ErrorBanner message={error} />}
          <Button type="submit" disabled={create.isPending || text.trim().length < 40}>
            {create.isPending ? "Creating…" : "Create book"}
          </Button>
          {text.trim().length > 0 && text.trim().length < 40 && (
            <span className="ml-3 text-xs text-charcoal/50">Add at least a paragraph (40+ characters).</span>
          )}
        </form>
      )}
    </Card>
  );
}
