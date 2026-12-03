import { PageHead } from "../components/ui";
import { ResourceList } from "../components/Resource";

export default function Contacts() {
  return (
    <>
      <PageHead title="Cariler" sub="Müşteri ve tedarikçi kartları. Alanları Ayarlar > Form Alanları'ndan değiştirebilirsiniz." />
      <ResourceList resource="contacts" />
    </>
  );
}
