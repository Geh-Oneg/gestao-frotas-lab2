
import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, formatDateTime } from "@/lib/api";
import Shell from "@/components/Shell";
import StatusBadge from "@/components/StatusBadge";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

export default function WorkshopDashboard() {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState(null);
  const [orderDetails, setOrderDetails] = useState(null);
  const [serviceType, setServiceType] = useState("");
  const [serviceDescription, setServiceDescription] = useState("");
  const [diagnosis, setDiagnosis] = useState("");
  const [savingService, setSavingService] = useState(false);

  const load = async () => {
    try {
      const { data } = await api.get("/service-orders");
      setOrders(data.filter((os) =>
        ["Em Manutenção", "Aguardando validação"].includes(os.status)
      ));
    } catch (err) {
      toast.error(err.response?.data?.detail || "Erro ao carregar OS");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const addService = async (osId) => {
    if (!serviceType.trim() || !serviceDescription.trim()) {
      toast.error("Preencha o tipo e a descrição do serviço.");
      return;
    }

    setSavingService(true);

    try {
      await api.post(`/workshop/service-orders/${osId}/items`, {
        service_type: serviceType.trim(),
        description: serviceDescription.trim(),
        diagnosis: diagnosis.trim() || null,
      });

      toast.success("Serviço cadastrado com sucesso!");

      setServiceType("");
      setServiceDescription("");
      setDiagnosis("");

      await load();
    } catch (err) {
      const detail = err.response?.data?.detail;
      toast.error(
        typeof detail === "string"
          ? detail
          : "Não foi possível cadastrar o serviço."
      );
    } finally {
      setSavingService(false);
    }
  };

  return (
    <Shell>
      <div className="space-y-5">
        <div>
          <p className="text-sm text-slate-500">Painel da oficina</p>
          <h1 className="text-3xl font-extrabold">
            Ordens de Serviço
          </h1>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          {loading ? (
            <p>Carregando...</p>
          ) : orders.length === 0 ? (
            <p>Nenhuma OS disponível.</p>
          ) : orders.map((os) => (
            <Card key={os.id} className="p-5 space-y-3">
              <div className="flex justify-between gap-2">
                <strong>{os.os_number}</strong>
                <StatusBadge status={os.status} />
              </div>

              <p className="text-sm">
                {os.vehicle_plate} — {os.vehicle_model}
              </p>

              <p className="text-sm text-slate-500">
                {formatDateTime(os.created_at)}
              </p>

              <p className="text-sm">{os.description}</p>

              <Button
                variant="outline"
onClick={async () => {
  if (selected?.id === os.id) {
    setSelected(null);
    setOrderDetails(null);
    return;
  }

  try {
    const { data } = await api.get(
      `/workshop/service-orders/${os.id}`
    );

    setSelected(data);
    setOrderDetails(data);
  } catch (err) {
    toast.error("Não foi possível carregar os detalhes da OS.");
  }
}}
              >
                {selected?.id === os.id ? "Fechar" : "Ver detalhes"}
              </Button>
              <Link to={`/os/${os.id}/print`}>
  <Button
    variant="outline"
    className="ml-2"
  >
    Visualizar / Imprimir OS
  </Button>
</Link>

              {selected?.id === os.id && (
                <div className="border-t pt-3 space-y-2 text-sm">
                  <p><strong>Motorista:</strong> {os.driver_name}</p>
                  <p><strong>KM:</strong> {os.km}</p>
                  <p><strong>Urgência:</strong> {os.urgency}</p>
                  <p><strong>Observações:</strong> {os.supervisor_notes || "Nenhuma"}</p>

<div className="border-t pt-4 mt-4 space-y-3">
  <h3 className="font-bold text-base">
    Serviços cadastrados
  </h3>

  {!orderDetails?.service_items?.length ? (
    <p className="text-slate-500">
      Nenhum serviço cadastrado.
    </p>
  ) : (
    orderDetails.service_items.map((item) => (
      <div
        key={item.id}
        className="border rounded-lg p-3 space-y-2 bg-slate-50"
      >
        <div className="flex justify-between gap-2">
          <strong>{item.service_type}</strong>

          <span className="text-amber-700 font-medium">
            {item.execution_status}
          </span>
        </div>

        <p>{item.description}</p>

        {item.diagnosis && (
          <p>
            <strong>Diagnóstico:</strong> {item.diagnosis}
          </p>
        )}

        <p className="text-xs text-slate-500">
          Registrado por: {item.created_by}
        </p>
      </div>
    ))
  )}
</div>                  
                  
{os.status === "Em Manutenção" && (
  <div className="border-t pt-4 mt-4 space-y-3">
    <h3 className="font-bold text-base">
      Adicionar serviço
    </h3>

    <input
      type="text"
      placeholder="Tipo de serviço (ex.: Freios)"
      value={serviceType}
      onChange={(e) => setServiceType(e.target.value)}
      className="w-full border rounded-md p-2"
    />

    <textarea
      placeholder="Descrição do serviço"
      value={serviceDescription}
      onChange={(e) => setServiceDescription(e.target.value)}
      className="w-full border rounded-md p-2"
      rows={3}
    />

    <textarea
      placeholder="Diagnóstico (opcional)"
      value={diagnosis}
      onChange={(e) => setDiagnosis(e.target.value)}
      className="w-full border rounded-md p-2"
      rows={2}
    />

    <Button
      onClick={() => addService(os.id)}
      disabled={savingService}
    >
      {savingService ? "Salvando..." : "Adicionar serviço"}
    </Button>
  </div>
)}                  

                </div>
              )}
            </Card>
          ))}
        </div>
      </div>
    </Shell>
  );
}
