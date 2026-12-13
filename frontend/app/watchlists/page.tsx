"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Loader2, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import {
  addWatchlistTicker,
  createWatchlist,
  deleteWatchlist,
  listWatchlistItems,
  listWatchlists,
  removeWatchlistTicker,
} from "@/lib/api";
import type { Watchlist, WatchlistItem } from "@/lib/types";
import { countLabel } from "@/lib/loading";
import { cn } from "@/lib/utils";

function WatchlistDetail({
  watchlist,
  onDeleted,
}: {
  watchlist: Watchlist;
  onDeleted: () => void;
}) {
  const queryClient = useQueryClient();
  const [tickerInput, setTickerInput] = useState("");

  const itemsQuery = useQuery({
    queryKey: ["watchlist-items", watchlist.id],
    queryFn: () => listWatchlistItems(watchlist.id),
  });

  const addMutation = useMutation({
    mutationFn: (ticker: string) => addWatchlistTicker(watchlist.id, ticker),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["watchlist-items", watchlist.id] });
      setTickerInput("");
    },
  });

  const removeMutation = useMutation({
    mutationFn: (itemId: string) => removeWatchlistTicker(watchlist.id, itemId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["watchlist-items", watchlist.id] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteWatchlist(watchlist.id),
    onSuccess: onDeleted,
  });

  const items = itemsQuery.data ?? [];
  const tickerCount = countLabel(itemsQuery, items.length, "ticker", "tickers");

  return (
    <Panel padding={false} className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border/60 px-5 py-4">
        <div>
          <h2 className="font-display text-lg font-medium">{watchlist.name}</h2>
          <p className="text-sm text-muted-foreground" data-testid="watchlist-ticker-count">
            {tickerCount ? (
              `${tickerCount} · autopilot re-runs`
            ) : itemsQuery.isError ? (
              <span className="text-destructive">Could not load tickers</span>
            ) : (
              <Skeleton className="h-4 w-36 align-middle" />
            )}
          </p>
        </div>
        <Button
          variant="ghost"
          className="text-destructive hover:text-destructive"
          disabled={deleteMutation.isPending}
          onClick={() => deleteMutation.mutate()}
        >
          <Trash2 className="h-4 w-4" />
          Delete
        </Button>
      </div>

      <div className="border-b border-border/60 px-5 py-4">
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const ticker = tickerInput.trim();
            if (!ticker) return;
            addMutation.mutate(ticker);
          }}
        >
          <input
            type="text"
            data-testid="watchlist-ticker-input"
            value={tickerInput}
            onChange={(e) => setTickerInput(e.target.value.toUpperCase())}
            placeholder="Add ticker (e.g. AAPL)"
            className="flex-1 rounded-lg border border-border/60 bg-background px-3 py-2 font-mono text-sm uppercase outline-none ring-accent focus:ring-1"
          />
          <Button type="submit" disabled={addMutation.isPending || !tickerInput.trim()}>
            {addMutation.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <>
                <Plus className="h-4 w-4" />
                Add
              </>
            )}
          </Button>
        </form>
        {addMutation.isError && (
          <p className="mt-2 text-sm text-destructive">
            {addMutation.error instanceof Error ? addMutation.error.message : "Failed to add ticker"}
          </p>
        )}
      </div>

      <ul className="divide-y divide-border/40">
        {itemsQuery.isLoading ? (
          [0, 1, 2].map((i) => (
            <li key={i} className="px-5 py-3">
              <Skeleton className="h-4 w-20" />
              <Skeleton className="mt-2 block h-3 w-28" />
            </li>
          ))
        ) : itemsQuery.isError ? (
          <li
            data-testid="watchlist-items-error"
            className="px-5 py-10 text-center text-sm text-destructive"
          >
            Could not load tickers.{" "}
            <button type="button" className="underline" onClick={() => void itemsQuery.refetch()}>
              Retry
            </button>
          </li>
        ) : items.length === 0 ? (
          <li className="px-5 py-10 text-center text-sm text-muted-foreground">
            No tickers yet — add symbols to monitor.
          </li>
        ) : (
          items.map((item: WatchlistItem) => (
            <li
              key={item.id}
              className="flex items-center justify-between gap-4 px-5 py-3 transition-colors hover:bg-surface-raised/40"
            >
              <div>
                <span className="font-mono font-medium text-foreground">{item.ticker_symbol}</span>
                <p className="text-xs text-muted-foreground">
                  Added {new Date(item.added_at).toLocaleDateString()}
                </p>
              </div>
              <button
                type="button"
                aria-label={`Remove ${item.ticker_symbol}`}
                disabled={removeMutation.isPending}
                onClick={() => removeMutation.mutate(item.id)}
                className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive"
              >
                <X className="h-4 w-4" />
              </button>
            </li>
          ))
        )}
      </ul>
    </Panel>
  );
}

export default function WatchlistsPage() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const watchlistsQuery = useQuery({
    queryKey: ["watchlists"],
    queryFn: listWatchlists,
  });

  const createMutation = useMutation({
    mutationFn: (name: string) => createWatchlist(name),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["watchlists"] });
      setSelectedId(created.id);
      setNewName("");
      setShowCreate(false);
    },
  });

  const watchlists = watchlistsQuery.data ?? [];
  const selected = watchlists.find((w) => w.id === selectedId) ?? watchlists[0] ?? null;

  return (
    <div>
      <PageHeader
        eyebrow="Autopilot"
        title="Watchlists"
        description="Track tickers for scheduled re-analysis and thesis-change alerts."
      />

      <div className="grid gap-6 lg:grid-cols-[240px_minmax(0,1fr)] animate-in animate-in-delay-1">
        <Panel padding={false} className="overflow-hidden" data-testid="watchlist-sidebar">
          <div className="flex items-center justify-between border-b border-border/60 px-4 py-3">
            <span className="text-sm font-medium">Lists</span>
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="rounded-lg p-1.5 text-accent transition-colors hover:bg-accent/10"
              aria-label="Create watchlist"
              data-testid="watchlist-create-toggle"
            >
              <Plus className="h-4 w-4" />
            </button>
          </div>

          {showCreate && (
            <form
              className="border-b border-border/60 p-3"
              onSubmit={(e) => {
                e.preventDefault();
                if (!newName.trim()) return;
                createMutation.mutate(newName.trim());
              }}
            >
              <input
                type="text"
                data-testid="watchlist-name-input"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Watchlist name"
                className="w-full rounded-lg border border-border/60 bg-background px-3 py-2 text-sm outline-none ring-accent focus:ring-1"
              />
              <Button
                type="submit"
                data-testid="watchlist-create-submit"
                className="mt-2 w-full"
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? "Creating…" : "Create"}
              </Button>
            </form>
          )}

          <ul className="divide-y divide-border/40">
            {watchlistsQuery.isLoading ? (
              [0, 1].map((i) => (
                <li key={i} className="px-4 py-3">
                  <Skeleton className="h-4 w-32" />
                </li>
              ))
            ) : watchlistsQuery.isError ? (
              <li
                data-testid="watchlists-error"
                className="px-4 py-8 text-center text-sm text-destructive"
              >
                Could not load watchlists.{" "}
                <button
                  type="button"
                  className="underline"
                  onClick={() => void watchlistsQuery.refetch()}
                >
                  Retry
                </button>
              </li>
            ) : watchlists.length === 0 ? (
              <li className="px-4 py-8 text-center text-sm text-muted-foreground">
                No watchlists — create one to start tracking.
              </li>
            ) : (
              watchlists.map((w) => (
                <li key={w.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(w.id)}
                    className={cn(
                      "flex w-full items-center gap-2 px-4 py-3 text-left text-sm transition-colors hover:bg-surface-raised/60",
                      selected?.id === w.id && "bg-accent/8 text-foreground ring-1 ring-inset ring-accent/20",
                    )}
                  >
                    <Eye className="h-4 w-4 shrink-0 text-accent" />
                    <span className="truncate font-medium">{w.name}</span>
                  </button>
                </li>
              ))
            )}
          </ul>
        </Panel>

        {watchlistsQuery.isLoading ? (
          <Panel className="min-h-[280px]" data-testid="watchlist-detail-loading">
            <Skeleton className="h-6 w-40" />
            <Skeleton className="mt-3 block h-4 w-36" />
          </Panel>
        ) : selected ? (
          <WatchlistDetail
            key={selected.id}
            watchlist={selected}
            onDeleted={() => {
              setSelectedId(null);
              void queryClient.invalidateQueries({ queryKey: ["watchlists"] });
            }}
          />
        ) : (
          <Panel className="flex min-h-[280px] items-center justify-center border-dashed">
            <p className="text-sm text-muted-foreground">
              Select or create a watchlist to manage tickers.
            </p>
          </Panel>
        )}
      </div>
    </div>
  );
}
