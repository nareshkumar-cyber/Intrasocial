import { motion } from 'framer-motion'
import { ArrowRight, Bot, Building2, Lock, MessageSquare, ShieldCheck, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button, Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'

const features = [
  {
    icon: Building2,
    title: 'Multi-Tenant Isolation',
    desc: 'Independent workspaces for colleges, companies, and institutions enforced by PostgreSQL Row-Level Security.',
  },
  {
    icon: MessageSquare,
    title: 'Real-Time Messaging',
    desc: 'Direct messages, group chats, and community channels powered by authenticated WebSockets & Redis Pub/Sub.',
  },
  {
    icon: Bot,
    title: 'Permission-Aware AI RAG',
    desc: 'Ask organizational questions with pgvector semantic search, Cross-Encoder reranking, and strict ACL checks.',
  },
  {
    icon: Users,
    title: 'Communities, Events & Polls',
    desc: 'Department feeds, interest groups, event check-ins, live polls, and signed-URL resource libraries.',
  },
  {
    icon: Lock,
    title: 'LAN & Cloud Ready',
    desc: 'Deploy seamlessly on public cloud HTTPS or air-gapped internal campus/corporate LAN infrastructure.',
  },
  {
    icon: ShieldCheck,
    title: 'Enterprise RBAC & Audit',
    desc: '7-tier role hierarchy, AI moderation queues, malware scanning hooks, and full security audit trails.',
  },
]

export function LandingPage() {
  return (
    <div className="min-h-screen bg-background">
      <header className="border-b bg-card/70 backdrop-blur sticky top-0 z-20">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5 font-bold text-xl">
            <div className="h-9 w-9 rounded-lg bg-primary text-primary-foreground flex items-center justify-center">
              <Building2 className="h-5 w-5" />
            </div>
            IntraSocial
          </div>
          <div className="flex items-center gap-3">
            <Link to="/login">
              <Button variant="ghost">Sign In</Button>
            </Link>
            <Link to="/register">
              <Button>Get Started</Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-16 space-y-16">
        <motion.section
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="text-center space-y-6 max-w-3xl mx-auto"
        >
          <span className="inline-flex items-center rounded-full border px-3 py-1 text-xs font-medium bg-card">
            Private Organizational Social & AI Knowledge Platform
          </span>
          <h1 className="text-4xl md:text-5xl font-bold tracking-tight">
            Your Organization&apos;s Private Social Network, Messaging &amp; AI Workspace
          </h1>
          <p className="text-lg text-muted-foreground">
            Built for universities, IT companies, and private organizations—combining rich social feeds,
            communities, real-time chat, events, and secure RAG knowledge discovery.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3">
            <Link to="/register">
              <Button size="lg">
                Create Account <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
            <Link to="/login">
              <Button size="lg" variant="outline">
                Sign In to Workspace
              </Button>
            </Link>
          </div>
        </motion.section>

        <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {features.map((f) => {
            const Icon = f.icon
            return (
              <Card key={f.title}>
                <CardHeader>
                  <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center mb-2">
                    <Icon className="h-5 w-5" />
                  </div>
                  <CardTitle className="text-base">{f.title}</CardTitle>
                </CardHeader>
                <CardContent className="text-sm text-muted-foreground">{f.desc}</CardContent>
              </Card>
            )
          })}
        </section>
      </main>
    </div>
  )
}
