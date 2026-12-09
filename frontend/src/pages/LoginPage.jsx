
import React, { useState } from "react";
import { useAuth } from "@/context/AuthContext";
import { useNavigate, Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import {
  Truck,
  LogIn,
  ClipboardList,
  Wrench,
  ShieldCheck,
  History,
} from "lucide-react";
import { formatApiError } from "@/lib/api";

export default function LoginPage() {
  const { login } = useAuth();
  const nav = useNavigate();

  const [matricula, setMatricula] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setLoading(true);

    try {
      const user = await login(matricula, password);
      toast.success(`Bem-vindo, ${user.name}`);

      // Preservado até integrarmos o perfil oficina.
      if (user.role === "supervisor") {
        nav("/admin");
      } else if (user.role === "oficina") {
        nav("/workshop");
      } else {
        nav("/driver");
      }
    } catch (err) {
      toast.error(
        formatApiError(err.response?.data?.detail) ||
          "Falha ao entrar"
      );
    } finally {
      setLoading(false);
    }
  };

  const features = [
    { icon: ClipboardList, label: "Ordens de Serviço" },
    { icon: Truck, label: "Veículos da Frota" },
    { icon: Wrench, label: "Manutenções" },
    { icon: History, label: "Histórico de OS" },
  ];

  return (
    <div className="relative min-h-screen overflow-hidden bg-[#07172e]">

      {/* IMAGEM OCUPANDO TODO O FUNDO */}
      <div className="absolute inset-0 bg-[#07172e]">
        <img
          src="/frota-login.png"
          alt="Frota de veículos em oficina"
          className="absolute inset-y-0 -left-[60px] h-full w-[75%] object-cover"
          style={{
            objectPosition: "70% center",
            maskImage: "linear-gradient(to right, black 70%, transparent 100%)",
            WebkitMaskImage: "linear-gradient(to right, black 70%, transparent 100%)",
          }}
        />

        {/* DEGRADÊ ESCURO NA ESQUERDA */}
        <div className="absolute inset-0 bg-gradient-to-r from-[#07172e]/90 via-[#07172e]/35 to-[#07172e]/15" />
      </div>

      {/* CONTEÚDO PRINCIPAL */}
      <div className="relative z-10 mx-auto flex min-h-screen w-full max-w-[1800px] flex-col px-6 py-5 sm:px-10 lg:px-12 lg:py-6">

        {/* IDENTIDADE */}
        <header className="flex items-center gap-3 text-white">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-sky-400/30 bg-sky-500/15 text-sky-300">
            <Truck size={26} strokeWidth={2} />
          </div>

          <div>
            <div className="font-display text-2xl font-bold leading-none">
              Gestão de Frotas
            </div>
            <div className="mt-1 text-sm text-slate-200">
              Módulo de Ordens de Serviço
            </div>
          </div>
        </header>

        {/* APRESENTAÇÃO + FORMULÁRIO */}
        <main className="grid flex-1 items-center gap-10 py-12 lg:grid-cols-[minmax(0,1fr)_minmax(340px,420px)] lg:gap-8 xl:gap-16">

          {/* TEXTO À ESQUERDA */}
          <section className="hidden max-w-xl text-white lg:block">

            <div className="mb-7 inline-flex items-center gap-2 rounded-full border border-sky-400/30 bg-slate-950/40 px-4 py-2 text-sm text-sky-200">
              <ShieldCheck size={16} />
              Laboratório de Estudos II
            </div>

            <h1 className="font-display text-4xl font-extrabold leading-tight tracking-tight xl:text-5xl">
              Ordens de Serviço
              <span className="block text-sky-400">
                para sua frota.
              </span>
            </h1>

            <div className="mt-6 h-1 w-24 rounded-full bg-sky-400" />

            <p className="mt-6 max-w-lg text-lg leading-relaxed text-white">
              Solicite, acompanhe e gerencie
              <br />
              manutenções com mais organização,
              <br />
              controle e eficiência.
            </p>

            <div className="mt-10 grid max-w-lg grid-cols-2 gap-3">
              {features.map(({ icon: Icon, label }) => (
                <div
                  key={label}
                  className="flex items-center gap-3 rounded-xl border border-white/15 bg-slate-950/45 p-4 backdrop-blur-sm"
                >
                  <Icon
                    size={22}
                    className="shrink-0 text-sky-300"
                  />
                  <span className="text-sm text-white">
                    {label}
                  </span>
                </div>
              ))}
            </div>
          </section>

          {/* FORMULÁRIO FLUTUANTE */}
          <section className="w-full">
            <Card className="w-full rounded-3xl border border-white/70 bg-white/95 p-5 shadow-2xl backdrop-blur-md sm:p-7">

              <h2 className="font-display text-2xl font-bold text-slate-900">
                Entrar no sistema
              </h2>

              <p className="mt-1 text-sm text-slate-500">
                Use sua matrícula e senha corporativa.
              </p>

              <form onSubmit={submit} className="mt-7 space-y-5">

                <div>
                  <Label htmlFor="matricula">
                    Matrícula
                  </Label>
                  <Input
                    id="matricula"
                    data-testid="login-matricula-input"
                    value={matricula}
                    onChange={(e) => setMatricula(e.target.value)}
                    placeholder="Ex: ADMIN001"
                    className="mt-2 h-12 font-mono uppercase"
                    required
                  />
                </div>

                <div>
                  <Label htmlFor="password">
                    Senha
                  </Label>
                  <Input
                    id="password"
                    type="password"
                    data-testid="login-password-input"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="mt-2 h-12"
                    required
                  />
                </div>

                <Button
                  type="submit"
                  disabled={loading}
                  data-testid="login-submit-btn"
                  className="h-12 w-full bg-gradient-to-r from-sky-500 to-blue-700 text-base font-semibold text-white hover:from-sky-600 hover:to-blue-800"
                >
                  <LogIn size={18} />
                  {loading ? "Entrando..." : "Entrar"}
                </Button>

                <div className="text-center">
                  <Link
                    to="/forgot"
                    data-testid="forgot-password-link"
                    className="text-sm text-blue-600 hover:underline"
                  >
                    Esqueci minha senha
                  </Link>
                </div>

              </form>

              <div className="mt-7 border-t border-slate-200 pt-6 text-center text-sm text-slate-600">
                Novo usuário?{" "}
                <Link
                  to="/register"
                  data-testid="go-to-register"
                  className="font-semibold text-blue-600 hover:underline"
                >
                  Solicitar cadastro
                </Link>
              </div>

            </Card>
          </section>
        </main>

        {/* RODAPÉ */}
        <footer className="text-xs text-slate-300">
          © {new Date().getFullYear()} Gestão de Frotas
          {" · "}
          Laboratório de Estudos II
        </footer>

      </div>
    </div>
  );
}
