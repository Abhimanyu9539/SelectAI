"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { apiFetch } from "@/lib/api";
import { cronToPreset, presetToCron, type SchedulePreset } from "@/lib/schedule";
import type { Connection, DashboardView } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

const SCHEDULES: { value: SchedulePreset["kind"]; label: string }[] = [
  { value: "off", label: "Off" },
  { value: "hourly", label: "Every hour" },
  { value: "daily", label: "Daily at" },
  { value: "weekdays", label: "Weekdays at" },
];

/** The settings of a dashboard, or of a new one without `dashboard`. onDone gets it as it was saved. */
export function DashboardSettingsDialog({
  open,
  dashboard,
  onDone,
  onClose,
}: {
  open: boolean;
  dashboard?: DashboardView;
  onDone: (saved: DashboardView) => void;
  onClose: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{dashboard ? "Dashboard settings" : "New dashboard"}</DialogTitle>
          <DialogDescription>
            {dashboard
              ? `All its reports come from ${dashboard.connection_name}.`
              : "All its reports come from one database, which can't be changed later."}
          </DialogDescription>
        </DialogHeader>
        <SettingsForm dashboard={dashboard} onDone={onDone} />
      </DialogContent>
    </Dialog>
  );
}

function SettingsForm({ dashboard, onDone }: { dashboard?: DashboardView; onDone: (saved: DashboardView) => void }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
    enabled: !dashboard,
  });
  const current = cronToPreset(dashboard?.schedule ?? null);

  const [name, setName] = useState(dashboard?.name ?? "");
  const [folder, setFolder] = useState(dashboard?.folder ?? "");
  const [picked, setPicked] = useState<string | null>(null);
  const [schedule, setSchedule] = useState(current);
  const [insightsOn, setInsightsOn] = useState(dashboard?.insights_on ?? true);

  const databases = (connections.data ?? []).map((c) => ({ value: c.id, label: c.name }));
  const connectionId = dashboard?.connection_id ?? picked ?? databases[0]?.value ?? null;
  // One set through the API stays as it is, unless another is picked.
  const schedules = current.kind === "custom" ? [...SCHEDULES, { value: current.kind, label: `Custom (${current.cron})` }] : SCHEDULES;

  function pickSchedule(kind: SchedulePreset["kind"]) {
    if (kind === "daily" || kind === "weekdays") {
      setSchedule({ kind, time: "time" in schedule ? schedule.time : "08:00" });
    } else {
      setSchedule(kind === "custom" ? current : { kind });
    }
  }

  function save(event: React.FormEvent) {
    event.preventDefault();
    submit(async () => {
      const settings = { name, folder, schedule: presetToCron(schedule), insights_on: insightsOn };
      const saved = await (dashboard
        ? apiFetch<DashboardView>(`/dashboards/${dashboard.id}`, { method: "PATCH", body: JSON.stringify(settings) })
        : apiFetch<DashboardView>("/dashboards", {
            method: "POST",
            body: JSON.stringify({ ...settings, connection_id: connectionId }),
          }));
      await queryClient.invalidateQueries({ queryKey: ["dashboards"] });
      onDone(saved);
    });
  }

  const problem = error ?? connections.error?.message;

  return (
    <form onSubmit={save} className="grid min-w-0 gap-4">
      <label className="flex flex-col gap-1.5 font-medium">
        Name
        <Input
          value={name}
          maxLength={80}
          required
          autoComplete="off"
          placeholder="e.g. Plant daily review"
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <label className="flex flex-col gap-1.5 font-medium">
        Folder (optional)
        <Input
          value={folder}
          maxLength={40}
          autoComplete="off"
          placeholder="e.g. Production"
          onChange={(event) => setFolder(event.target.value)}
        />
      </label>
      {!dashboard && (
        <div className="flex flex-col gap-1.5 font-medium">
          <span aria-hidden>Database</span>
          <Select items={databases} value={connectionId} onValueChange={(id) => id && setPicked(id)}>
            <SelectTrigger aria-label="Database" className="w-full">
              <SelectValue placeholder="No database" />
            </SelectTrigger>
            <SelectContent>
              {databases.map((item) => (
                <SelectItem key={item.value} value={item.value}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}
      <div className="flex flex-col gap-1.5 font-medium">
        <span aria-hidden>Refresh by itself</span>
        <div className="flex gap-2">
          <Select items={schedules} value={schedule.kind} onValueChange={(kind) => kind && pickSchedule(kind)}>
            <SelectTrigger aria-label="Refresh by itself" className="flex-1">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {schedules.map((item) => (
                <SelectItem key={item.value} value={item.value}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {"time" in schedule && (
            <Input
              type="time"
              aria-label="Time"
              required
              value={schedule.time}
              onChange={(event) => setSchedule({ ...schedule, time: event.target.value })}
              className="w-32"
            />
          )}
        </div>
      </div>
      <label className="flex items-start gap-3">
        <Switch checked={insightsOn} onCheckedChange={setInsightsOn} />
        Write a one-line insight under each report (one Claude call per report per refresh)
      </label>
      {problem && (
        <p role="alert" className="break-words text-destructive">
          {problem}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending || !name.trim() || connectionId === null}>
          {dashboard ? "Save changes" : "Create dashboard"}
        </Button>
      </DialogFooter>
    </form>
  );
}
