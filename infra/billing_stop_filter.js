// A Pub/Sub transform on the billing-stop topic. Cloud Billing publishes the budget's state
// about every 20 minutes, and each notice that reached the billing-stop workflow would cost
// Workflows steps, so a notice whose cost is below its budget is dropped here. Every other
// message, including one this code cannot read, is published, and the workflow decides.
function keepNoticesAtBudget(message, metadata) {
  // A transform that throws makes Pub/Sub refuse the publish, and Cloud Billing reports no
  // refused notice, so the stop would never see it: any error keeps the message instead.
  try {
    const notice = JSON.parse(message.data);
    if (
      typeof notice.costAmount === "number" &&
      typeof notice.budgetAmount === "number" &&
      notice.costAmount < notice.budgetAmount
    ) {
      return null;
    }
  } catch (error) {}
  return message;
}
