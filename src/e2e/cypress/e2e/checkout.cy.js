import CheckoutAddress from "../pages/CheckoutAddress";
import CheckoutOrder from "../pages/CheckoutOrder";
import Cart from "../pages/Cart";
import Product from "../pages/Product";

const cart = new Cart();
const checkout = new CheckoutAddress();
const checkoutOrder = new CheckoutOrder();
const product1 = new Product("d27cf49f-b689-4a75-a249-d373e0330bb5");
const product2 = new Product("4f18544b-70a5-4352-8e19-0d070f46745d");

describe("testing checkout", () => {
  describe("single product", () => {
    beforeEach(() => {
      product1.visit();
      product1.addToCart().click();
      cart.checkout().click();
    });

    it("should visit checkout", () => {
      checkout.visit();
    });

    it("should process order", () => {
      checkout.visit();

      const email = `baseline-${Date.now()}@example.com`;
      checkout.populate(
        "Portfolio", "Baseline", email, "42 Test Avenue", "Test City", "CA", "22222"
      );

      new CheckoutAddress().submit();

      new CheckoutAddress().submit();

      new CheckoutAddress().submit();

      checkoutOrder.shipping().should("contain.text", "$10");
      checkoutOrder.tax().should("contain.text", "$5");
      checkoutOrder.subtotal().should("contain.text", "$350");
      checkoutOrder.total().should("contain.text", "$365");

      cy.request("/proxy/orders").then(({ body }) => {
        const order = body.find((entry) => entry.shippingAddress?.email === email);
        expect(order, "persisted activation request").to.exist;
        expect(order.shippingAddress.address1).to.equal("42 Test Avenue");
        expect(order.shippingAddress.zipCode).to.equal("22222");
        expect(order.items[0].productId).to.equal("d27cf49f-b689-4a75-a249-d373e0330bb5");
        expect(order.items[0].unitCost).to.equal(350);
      });

      cy.screenshot("local-activation-success", { capture: "viewport" });
    });
  });

  describe("multiple products", () => {
    beforeEach(() => {
      product1.visit();
      product1.addToCart().click();
      product2.visit();
      product2.addToCart().click();
      cart.checkout().click();
    });

    it("should visit checkout", () => {
      checkout.visit();
    });

    it("should process order", () => {
      checkout.visit();

      new CheckoutAddress().submit();

      new CheckoutAddress().submit();

      new CheckoutAddress().submit();

      checkoutOrder.shipping().should("contain.text", "$10");
      checkoutOrder.tax().should("contain.text", "$5");
      checkoutOrder.subtotal().should("contain.text", "$470");
      checkoutOrder.total().should("contain.text", "$485");
    });
  });
});
