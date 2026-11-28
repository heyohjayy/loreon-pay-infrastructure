package africa.loreon.pay.ui.services.metadata.providers;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import africa.loreon.pay.ui.services.metadata.MetadataSet;
import java.util.Map;
import org.junit.jupiter.api.Test;

class KubernetesMetadataProviderTests {

  @Test
  void returnsNoKubernetesMetadataOutsideAConfiguredPod() {
    assertNull(KubernetesMetadataProvider.fromEnvironment(Map.of()));
    assertNull(KubernetesMetadataProvider.fromEnvironment(Map.of("METADATA_KUBERNETES_POD_NAME", "")));
  }

  @Test
  void readsPodMetadataWithoutAServiceAccountToken() {
    MetadataSet metadata = KubernetesMetadataProvider.fromEnvironment(Map.of(
      "METADATA_KUBERNETES_POD_NAME", "ui-example",
      "METADATA_KUBERNETES_NAMESPACE", "production",
      "METADATA_KUBERNETES_NODE_NAME", "worker-example"
    ));

    assertEquals("k8s", metadata.getName());
    assertEquals("ui-example", metadata.getAttribute("pod.name").getValue());
    assertEquals("production", metadata.getAttribute("pod.namespace").getValue());
    assertEquals("worker-example", metadata.getAttribute("node.name").getValue());
  }
}
