import Checkout from "./Checkout";

class CheckoutAddress extends Checkout {
  constructor() {
    super();
  }

  populate(firstName, lastName, email, address, city, state, zip) {
    this.populateField("firstName", firstName);
    this.populateField("lastName", lastName);
    this.populateField("email", email);
    this.populateField("address1", address);
    this.populateField("city", city);
    this.populateField("zipCode", zip);

    this.populateField("state", state);
  }
}

module.exports = CheckoutAddress;
