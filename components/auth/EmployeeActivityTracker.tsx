"use client";

import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { getBrowserSupabase } from "@/lib/supabase";
import {
  closeEmployeeWorkLog,
  EMPLOYEE_COMPANY_CHANGED_EVENT,
  getSelectedEmployeeCompanyId,
  setActiveEmployeeWorkLog,
  setEmployeeAccessToken,
} from "@/lib/employee-work-logs";

type AssignmentRow = {
  company_id: string;
};

type OpenWorkLogRow = {
  id: string;
  company_id: string;
  login_time: string;
  logout_time: string | null;
};

export function createSerialTaskQueue() {
  let tail: Promise<void> = Promise.resolve();
  return function enqueue(task: () => Promise<void>): Promise<void> {
    const next = tail.then(task, task);
    tail = next.catch(() => {});
    return next;
  };
}

export function EmployeeActivityTracker() {
  const userIdRef = useRef<string | null>(null);

  useEffect(() => {
    const supabase = getBrowserSupabase();
    let disposed = false;
    let activeCompanyId: string | null = null;
    let desiredCompanyId = getSelectedEmployeeCompanyId();
    const enqueue = createSerialTaskQueue();

    async function getCompanyIds(userId: string) {
      const result = await supabase
        .from("company_employees")
        .select("company_id")
        .eq("employee_id", userId)
        .returns<AssignmentRow[]>();
      if (result.error) throw new Error(result.error.message);
      return [...new Set((result.data ?? []).map((row) => row.company_id))];
    }

    async function startWorkLog(userId: string, preferredCompanyId?: string | null) {
      if (disposed || userIdRef.current !== userId) return;
      try {
        const { data: existingSession, error: sessionError } =
          await supabase.auth.getSession();
        if (sessionError) throw new Error(sessionError.message);
        const accessToken = existingSession.session?.access_token;
        if (!accessToken) return;

        const { data: profile, error: profileError } = await supabase
          .from("profiles")
          .select("role")
          .eq("id", userId)
          .returns<{ role: string }[]>()
          .maybeSingle();
        if (profileError) throw new Error(profileError.message);
        if (profile?.role !== "employee") return;

        const companyIds = await getCompanyIds(userId);
        if (companyIds.length === 0) return;
        const companyId =
          preferredCompanyId && companyIds.includes(preferredCompanyId)
            ? preferredCompanyId
            : desiredCompanyId && companyIds.includes(desiredCompanyId)
              ? desiredCompanyId
              : companyIds[0];

        const { data: existingLogId } = getStoredLog(userId);
        if (existingLogId) {
          const { data: existingLog, error } = await supabase
            .from("employee_work_logs")
            .select("id, company_id, login_time, logout_time")
            .eq("id", existingLogId)
            .eq("user_id", userId)
            .returns<OpenWorkLogRow[]>()
            .maybeSingle();
          if (error) throw new Error(error.message);
          if (
            existingLog &&
            !existingLog.logout_time &&
            (!preferredCompanyId || existingLog.company_id === companyId)
          ) {
            activeCompanyId = existingLog.company_id;
            desiredCompanyId = existingLog.company_id;
            setActiveEmployeeWorkLog(userId, existingLog.login_time, {
              id: existingLog.id,
              companyId: existingLog.company_id,
            });
            return;
          }
          if (existingLog && !existingLog.logout_time && existingLog.company_id !== companyId) {
            await closeEmployeeWorkLog();
          }
        }

        const { data: openLog, error: openLogError } = await supabase
          .from("employee_work_logs")
          .select("id, company_id, login_time, logout_time")
          .eq("user_id", userId)
          .eq("company_id", companyId)
          .is("logout_time", null)
          .returns<OpenWorkLogRow[]>()
          .maybeSingle();
        if (openLogError) throw new Error(openLogError.message);
        if (openLog) {
          activeCompanyId = openLog.company_id;
          desiredCompanyId = openLog.company_id;
          setActiveEmployeeWorkLog(userId, openLog.login_time, {
            id: openLog.id,
            companyId: openLog.company_id,
          });
          return;
        }

        if (disposed || userIdRef.current !== userId) return;
        const { data: createdLog, error: insertError } = await supabase
          .from("employee_work_logs")
          .insert({ user_id: userId, company_id: companyId })
          .select("id, login_time")
          .returns<{ id: string; login_time: string }[]>()
          .single();
        if (insertError) throw new Error(insertError.message);
        if (!createdLog) throw new Error("The employee work log was not returned.");
        activeCompanyId = companyId;
        desiredCompanyId = companyId;
        setActiveEmployeeWorkLog(userId, createdLog.login_time, {
          id: createdLog.id,
          companyId,
        });
      } catch (error) {
        toast.error(
          error instanceof Error
            ? `Unable to record employee activity: ${error.message}`
            : "Unable to record employee activity.",
        );
      }
    }

    function getStoredLog(userId: string) {
      const id = sessionStorage.getItem("finora-active-work-log-id");
      const storedUserId = sessionStorage.getItem("finora-active-work-log-user-id");
      return { data: id && storedUserId === userId ? id : null };
    }

    function handlePageHide() {
      activeCompanyId = null;
      void closeEmployeeWorkLog(true).catch((error: unknown) => {
        toast.error(
          error instanceof Error
            ? `Unable to close employee work log: ${error.message}`
            : "Unable to close employee work log.",
        );
      });
    }

    function handleCompanyChange(event: Event) {
      const nextCompanyId = (event as CustomEvent<string>).detail;
      if (!nextCompanyId || nextCompanyId === desiredCompanyId) return;
      const userId = userIdRef.current;
      if (!userId) return;
      desiredCompanyId = nextCompanyId;
      void enqueue(async () => {
        if (disposed || userIdRef.current !== userId) return;
        const targetCompanyId = desiredCompanyId;
        if (!targetCompanyId || activeCompanyId === targetCompanyId) return;
        await closeEmployeeWorkLog();
        activeCompanyId = null;
        await startWorkLog(userId, targetCompanyId);
      }).catch((error: unknown) => {
        toast.error(
          error instanceof Error
            ? `Unable to switch employee work log: ${error.message}`
            : "Unable to switch employee work log.",
        );
      });
    }

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      setEmployeeAccessToken(session?.access_token ?? null);
      const nextUserId = session?.user.id ?? null;
      if (nextUserId === userIdRef.current) return;
      userIdRef.current = nextUserId;
      if (!nextUserId) {
        activeCompanyId = null;
        desiredCompanyId = null;
        return;
      }
      queueMicrotask(() => {
        void enqueue(() => startWorkLog(nextUserId));
      });
    });
    window.addEventListener("pagehide", handlePageHide);
    window.addEventListener(EMPLOYEE_COMPANY_CHANGED_EVENT, handleCompanyChange);

    void supabase.auth.getSession().then(({ data, error }) => {
      if (error) {
        toast.error(`Unable to check employee session: ${error.message}`);
        return;
      }
      setEmployeeAccessToken(data.session?.access_token ?? null);
      const nextUserId = data.session?.user.id ?? null;
      userIdRef.current = nextUserId;
      if (nextUserId) {
        void enqueue(() => startWorkLog(nextUserId));
      }
    });

    return () => {
      disposed = true;
      setEmployeeAccessToken(null);
      subscription.unsubscribe();
      window.removeEventListener("pagehide", handlePageHide);
      window.removeEventListener(
        EMPLOYEE_COMPANY_CHANGED_EVENT,
        handleCompanyChange,
      );
    };
  }, []);

  return null;
}
