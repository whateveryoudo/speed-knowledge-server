import {
  OnGatewayConnection,
  WebSocketGateway,
  OnGatewayDisconnect,
  WebSocketServer,
} from "@nestjs/websockets";
import { HttpService } from "@nestjs/axios";
import { firstValueFrom } from "rxjs";
import { Socket } from "socket.io";
import { Logger } from "@nestjs/common";
import { Server } from "socket.io";

@WebSocketGateway({
  namespace: "/notification",
  cors: {
    origin: process.env.CORS_ORIGIN,
    credentials: true,
  },
})
export class NotificationGateway
  implements OnGatewayConnection, OnGatewayDisconnect
{
  @WebSocketServer()
  server: Server;

  private logger = new Logger(NotificationGateway.name);
  constructor(private readonly httpService: HttpService) {}

  async handleConnection(client: Socket) {
    try {
      const ticket = client.handshake.auth.ticket as string;
      if (!ticket) {
        throw new Error("Ticket is required");
      }
      const response = await firstValueFrom(
        this.httpService.get<{ data?: { id: number }; id?: number }>(
          `${process.env.PYTHON_SERVER_URL}/api/v1/internal/auth/ws-ticket/valid`,
          {
            headers: {
              "X-Internal-Token": process.env.INTERNAL_SERVICE_TOKEN,
              "X-WS-Ticket": ticket,
            },
          },
        ),
      );
      const user = response.data?.data ?? response.data;
      if (!user?.id) {
        throw new Error("Invalid ticket");
      }
      client.data.userId = user.id;
      await client.join(this.userRoom(user.id));
      this.logger.log(
        `joined room=${this.userRoom(user.id)} sid=${client.id} user=${user.id}`,
      );
    } catch (error) {
      client.disconnect();
      return;
    }
  }

  private userRoom(userId: number) {
    return `user:${userId}`;
  }

  handleDisconnect(client: Socket) {
    this.logger.log(`客户端断开: ${client.id}`);
  }
  emitToUser(userId: number, event: string, payload: any) {
    this.server.to(this.userRoom(userId)).emit(event, payload);
  }
}
