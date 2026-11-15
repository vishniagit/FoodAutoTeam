import { msg } from "../../i18n/ru";
import { date } from "../../lib/format";
import { useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { data, type Task } from ".././content";
import { useLab } from ".././context";
import {
  Button,
  Card,
  Badge,
  Avatar,
  Input,
  Toolbar,
  FilterChip,
} from "../../ui/primitives";
import { Kanban, VirtualTaskList } from "../../ui/data";
import { Tabs, Dialog } from "../../ui/overlays";
import { TaskList } from "../shared";
export default function Tasks() {
  const { inspect } = useLab();
  const [tasks, setTasks] = useState<Task[]>(data.tasks);
  const [view, setView] = useState("list");
  const [filter, setFilter] = useState("all");
  const [create, setCreate] = useState(false);
  const [name, setName] = useState("");
  const columns = [
    msg("zaplanirovano"),
    msg("v_rabote"),
    msg("proverka"),
    msg("gotovo"),
  ];
  const rows = tasks.filter(
    (t) => filter === "all" || t.priority === msg("vysokii"),
  );
  return (
    <div className="stack">
      <Toolbar>
        <Tabs
          value={view}
          onChange={setView}
          items={[
            { value: "list", label: msg("spisok") },
            { value: "kanban", label: msg("kanban") },
          ]}
        />
        <FilterChip
          active={filter === "urgent"}
          onClick={() => setFilter((v) => (v === "all" ? "urgent" : "all"))}
        >
          {msg("vysokii_prioritet")}
        </FilterChip>
        <span className="grow" />
        <Button
          variant="primary"
          icon={<Plus size={16} />}
          onClick={() => setCreate(true)}
        >
          {msg("sozdat_zadachu")}
        </Button>
      </Toolbar>
      {view === "list" ? (
        <Card>
          <VirtualTaskList
            items={rows}
            label={`${rows.length} задач`}
            renderItem={(task) => <TaskList tasks={[task]} />}
          />
        </Card>
      ) : (
        <Kanban
          items={rows}
          columns={columns}
          groupBy={(t) => t.status}
          render={(t) => (
            <button className="task-card" onClick={() => inspect(t)}>
              <Badge
                tone={t.priority === msg("vysokii") ? "warning" : "neutral"}
              >
                {t.group}
              </Badge>
              <h3>{t.title}</h3>
              <div className="row-between">
                <Avatar name={t.owner} initials={t.initials} />
                <small>{t.due ? date(t.due) : msg("net_dannyh")}</small>
              </div>
            </button>
          )}
          onMove={(item, status) =>
            setTasks((prev) =>
              prev.map((t) => (t.id === item.id ? { ...t, status } : t)),
            )
          }
        />
      )}
      <Dialog
        open={create}
        onOpenChange={setCreate}
        title={msg("sozdat_zadachu")}
        description={msg(
          "zadacha_poyavitsya_v_makete_i_sohranitsya_do_uhoda_s_ekr",
        )}
      >
        <Input
          label={msg("nazvanie_zadachi")}
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <Button
          variant="primary"
          disabled={!name.trim()}
          onClick={() => {
            setTasks((prev) => [
              ...prev,
              {
                id: `local-${Date.now()}`,
                title: name,
                owner: msg("vy"),
                initials: msg("vy_2"),
                status: msg("zaplanirovano"),
                priority: msg("obychnyi"),
                due: "2026-11-16",
                group: msg("komanda"),
              },
            ]);
            setCreate(false);
            setName("");
            toast.success(msg("zadacha_sozdana_v_makete"));
          }}
        >
          {msg("sozdat_zadachu")}
        </Button>
      </Dialog>
    </div>
  );
}
