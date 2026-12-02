"use client";

import { ProtectedShell } from "@/components/auth/ProtectedShell";
import { ChatPanel } from "@/components/chat/ChatPanel";

export default function ChatPage() {
  return (
    <ProtectedShell>
      {() => <ChatPanel />}
    </ProtectedShell>
  );
}
