package africa.loreon.pay.orders.config.messaging;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

// Check the queue definition without starting or changing a RabbitMQ broker.
class RabbitMQMessagingConfigTests {

  @Test
  void ordersQueueIsDurableAndUsesQuorum() {
    var queue = new RabbitMQMessagingConfig().queue();

    assertThat(queue.getName()).isEqualTo("orders-orders-queue");
    assertThat(queue.isDurable()).isTrue();
    assertThat(queue.getArguments()).containsEntry("x-queue-type", "quorum");
    assertThat(queue.getArguments()).containsEntry("x-quorum-initial-group-size", 3);
  }
}
