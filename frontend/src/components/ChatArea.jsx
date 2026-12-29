import AiBanner from './AiBanner.jsx'
import ChatInput from './ChatInput.jsx'
import MessageList from './MessageList.jsx'
import Navbar from './Navbar.jsx'

export default function ChatArea({ user }) {
  return (
    <main className="relative flex min-w-0 flex-1 flex-col">
      <Navbar user={user} />
      <MessageList user={user} />
      <AiBanner />
      <ChatInput />
    </main>
  )
}
